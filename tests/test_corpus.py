"""문헌 파이프라인. 네트워크·모델·LLM 없이 돈다."""
import io
import json
import re
import urllib.parse
from pathlib import Path

import numpy as np
import pytest

from paper_agent.rag import cli, corpus, kci, sources
from paper_agent.rag.embed import HashEmbedder, benchmark, embed_text, text_hash
from paper_agent.rag.records import (
    PaperRecord,
    detect_language,
    make_paper_id,
    openalex_to_record,
    restore_abstract,
)
from paper_agent.rag.store import Store

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).parent / "fixtures"
TOPICS = ["framing", "trust", "advertising", "privacy"]


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPER_AGENT_WORK", str(tmp_path))
    for name in ("OPENALEX_API_KEY", "KCI_API_KEY", "QDRANT_URL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(sources, "ENV_FILE", tmp_path / "no.env")


def work(number: int, refs=()) -> dict:
    topic = TOPICS[number % 4]
    words = [f"{topic}word{i}" for i in range(20)] + [f"paper{number}"]
    return {"id": f"https://openalex.org/W{number}", "doi": f"https://doi.org/10.1/X{number}",
            "title": f"{topic} study {number}", "publication_year": 2020,
            "primary_location": {"license": "cc-by", "source": {"display_name": "Journal", "issn_l": "0021-9916"}},
            "abstract_inverted_index": {w: [i] for i, w in enumerate(words)},
            "referenced_works": [f"https://openalex.org/W{r}" for r in refs], "cited_by_count": 100 - number}


def fake_works() -> dict[int, dict]:
    """W1~W10은 시드(같은 주제를 인용), W11~W40은 참고문헌."""
    works = {n: work(n, refs=[m for m in range(11, 41) if m % 4 == n % 4]) for n in range(1, 11)}
    works.update({n: work(n) for n in range(11, 41)})
    return works


class FakeOpenAlex:
    def __init__(self):
        self.urls, self.works = [], fake_works()

    def __call__(self, request, timeout=0):
        self.urls.append(request.full_url)
        query = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(request.full_url).query))
        match = re.search(r"openalex_id:([^,]+)", query["filter"])
        if match:
            results = [self.works[int(i[1:])] for i in match.group(1).split("|")]
        else:
            results = [self.works[n] for n in range(1, 11)]
        return io.BytesIO(json.dumps({"results": results}).encode())


def config(**changes) -> corpus.CorpusConfig:
    values = {"target": 40, "embedder": "hash", "kci": "off", "http_interval": 0, "opener": FakeOpenAlex()}
    return corpus.CorpusConfig(**{**values, **changes})


def live(tmp_path) -> str | None:
    with Store(tmp_path) as store:
        return store.live()


def snapshot(run_dir: Path) -> dict:
    return {p.relative_to(run_dir).as_posix(): p.read_bytes() for p in sorted(run_dir.rglob("*"))
            if p.is_file() and p.suffix != ".sqlite"}


def test_restore_abstract_and_language():
    assert restore_abstract({"world": [1], "hello": [0, 2]}) == "hello world hello"
    assert restore_abstract(None) == ""
    assert detect_language("알고리즘 추천 뉴스 (AI) 이용 효과") == "ko"
    assert detect_language("News trust and framing") == "en"
    record = openalex_to_record({**work(1), "language": "ko"}, "2026-12-22")
    assert record.language == "en" and record.paper_id == "doi:10.1/x1" and record.collected_at == "2026-12-22"
    assert make_paper_id("", "A: Title!", 2020, "1") == make_paper_id("", "a title", 2020, "1")
    assert make_paper_id("", "a title", 2020, "2") != make_paper_id("", "a title", 2020, "1")


def test_full_run_and_same_date_twice_is_identical(tmp_path):
    cfg = config()
    run_dir = corpus.run_dir_for("2026-12-22")
    results = corpus.run_pipeline(run_dir, cfg)
    assert results["quality_gate"]["count"] == 40
    assert results["shared_index_check"]["passed"] and live(tmp_path) == "corpus_2026-12-22"
    assert json.loads((run_dir / "shared_index_check.json").read_text("utf-8"))["queries"] == 10
    calls, first = len(cfg.opener.urls), snapshot(run_dir)
    assert all("to_publication_date%3A2026-12-22" in u for u in cfg.opener.urls[:1])
    corpus.run_pipeline(run_dir, cfg)
    assert len(cfg.opener.urls) == calls  # 저장한 응답을 다시 쓴다
    assert snapshot(run_dir) == first
    with Store(tmp_path) as store:
        vector = HashEmbedder().encode(["trustword1 trustword2"])[0]
        hits = store.dense_search(vector, 3, exclude=["doi:10.1/x1"])  # alias로 검색
    assert len(hits) == 3 and all(h["paper_id"] != "doi:10.1/x1" and h["license"] == "cc-by" for h in hits)


def test_rerunning_older_date_after_newer_keeps_its_files(tmp_path):
    first, second = corpus.run_dir_for("2026-12-22"), corpus.run_dir_for("2026-12-29")
    cfg = config()
    corpus.run_pipeline(first, cfg)
    corpus.run_pipeline(second, config())
    before = snapshot(first)
    corpus.run_pipeline(first, cfg)
    assert snapshot(first) == before and live(tmp_path) == "corpus_2026-12-29"


class Degraded(HashEmbedder):
    name = "degraded"

    def encode(self, texts):
        vectors = np.random.default_rng(0).normal(size=(len(texts), 16)).astype(np.float32)
        return vectors / np.linalg.norm(vectors, axis=1, keepdims=True)


def test_damaged_shared_index_keeps_alias(tmp_path):
    corpus.run_pipeline(corpus.run_dir_for("2026-12-22"), config())
    bad_dir = corpus.run_dir_for("2026-12-29")
    bad = config(embedder=Degraded())
    results = corpus.run_pipeline(bad_dir, bad, until="shared_index_check")
    assert results["shared_index_check"]["passed"] is False
    with pytest.raises(corpus.SwapRefused):
        corpus.swap_alias(bad_dir, bad)
    assert live(tmp_path) == "corpus_2026-12-22"


def test_changed_rerun_and_older_backfill_do_not_break_live(tmp_path):
    corpus.run_pipeline(corpus.run_dir_for("2026-12-22"), config())
    corpus.run_pipeline(corpus.run_dir_for("2026-12-22"), config(prefix=False, max_queries=5),
                        until="upsert_new_collection")
    assert live(tmp_path) == "corpus_2026-12-22"  # 내용이 달라져도 서비스 중인 것은 그대로
    old = corpus.run_dir_for("2026-12-15")
    corpus.run_pipeline(old, config())
    assert live(tmp_path) == "corpus_2026-12-22"
    assert json.loads((old / "swap.json").read_text("utf-8"))["skipped"]


@pytest.mark.parametrize("changes, message", [({"min_papers": 41}, "편수"), ({"min_abstract": 10_000}, "비율")])
def test_quality_failure(changes, message):
    run_dir = corpus.run_dir_for("2026-12-22")
    with pytest.raises(corpus.QualityError, match=message):
        corpus.run_pipeline(run_dir, config(**changes))
    assert not (run_dir / "corpus.jsonl").exists() and (run_dir / "quality.json").exists()


def test_duplicate_rate_failure():
    run_dir = corpus.run_dir_for("2026-12-22")
    rows = [openalex_to_record(work(n), "2026-12-22").model_copy(update={"title": "same"}) for n in range(1, 5)]
    run_dir.mkdir(parents=True)
    (run_dir / "normalized.jsonl").write_text("".join(r.model_dump_json() + "\n" for r in rows), "utf-8")
    with pytest.raises(corpus.QualityError, match="중복률"):
        corpus.quality_gate(run_dir, config(min_papers=1))


def test_merge_prefers_kci_and_keeps_references():
    run_dir = corpus.run_dir_for("2026-12-22")
    run_dir.mkdir(parents=True)
    total, items = kci.parse_search((FIXTURES / "kci_search.xml").read_bytes())
    twin = {**work(5), "title": "Algorithmic News Use and Trust", "publication_year": 2021, "doi": "10.9/abc"}
    citing = work(6, refs=[5, 999])
    rows = [{"source": "openalex", "work": twin}, {"source": "openalex", "work": citing},
            {"source": "kci", "work": items[0]}]
    (run_dir / "harvest.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), "utf-8")
    assert corpus.normalize(run_dir, config())["count"] == 2
    records = {r.source: r for r in corpus._records(run_dir / "normalized.jsonl")}
    merged = records["kci"]
    assert merged.title.startswith("알고리즘") and merged.source_id == "ART000000001"
    assert merged.doi == "10.9/abc" and merged.paper_id == "doi:10.9/abc" and merged.license == "UNVERIFIED"
    assert records["openalex"].references == ["doi:10.9/abc", "openalex:W999"]


def test_different_dois_are_not_merged():
    a = openalex_to_record(work(1), "d").model_copy(update={"title": "t"})
    b = openalex_to_record(work(2), "d").model_copy(update={"title": "t"})
    assert len(corpus.merge_records([(a, []), (b, [])])[0]) == 2


def test_kci_parse_errors_and_key():
    total, items = kci.parse_search((FIXTURES / "kci_search.xml").read_bytes())
    assert total == 2 and items[0]["authors"] == ["홍길동"] and items[0]["cited_by_count"] == 7
    assert items[0]["abstract"].startswith("이 연구는") and items[0]["year"] == 2021
    with pytest.raises(kci.KciError, match="등록되지 않은 key"):
        kci.parse_search((FIXTURES / "kci_error.xml").read_bytes())
    for payload in (b'<!DOCTYPE a [<!ENTITY x "y">]><a>&x;</a>',
                    '<?xml version="1.0" encoding="UTF-16"?><!DOCTYPE a><a/>'.encode("utf-16")):
        with pytest.raises(kci.KciError, match="DTD"):
            kci.parse_xml(payload)
    with pytest.raises(kci.KciKeyMissing, match="KCI_API_KEY"):
        kci.require_key()
    with pytest.raises(kci.KciNotFetched):
        corpus.harvest(corpus.run_dir_for("2026-12-22"), config(kci="on"))


def test_sharing_priority_request_limit_and_coverage(monkeypatch):
    class Client:
        def __init__(self):
            self.params = []

        def get(self, base, params):
            self.params.append(params)
            if "group_by" in params:
                count = 1 if "has_abstract" in params["filter"] else 4
                return {"group_by": [{"key": "2020", "count": count}]}
            match = re.search(r"openalex_id:([^,]+)", params["filter"])
            if match:
                return {"results": [work(int(i[1:])) for i in match.group(1).split("|")]}
            return {"results": [work(1, refs=[50, 60]), work(2, refs=[60])]}

    monkeypatch.setenv("OPENALEX_API_KEY", "k")
    client = Client()
    works = sources.harvest_openalex(client, ["0021-9916"], "2026-12-22", 2015, target=8, max_requests=60)
    assert client.params[1]["filter"].startswith("openalex_id:W60|W50") and len(works) == 4
    assert client.params[0]["api_key"] == "k"
    limited = Client()
    assert len(sources.harvest_openalex(limited, ["x"], "2026-12-22", 2015, target=8, max_requests=1)) == 2
    assert len(limited.params) == 1
    rows = sources.coverage(Client(), [{"name": "J", "issn": "0021-9916"}], 2020, 2020)
    assert rows[0]["abstract_rate"] == 0.25


def test_plan_and_journals(capsys):
    assert cli.main(["plan", "--target", "400"]) == 0
    plan = json.loads(capsys.readouterr().out)
    assert plan["seeds"] == 100 and plan["min_requests"] == 7 and plan["expected_requests"] == 11 and plan["kci_min_requests"] == 50
    data = sources.load_journals()
    assert len(data["catalog"]) == 50
    for journal in data["catalog"] + data["openalex_seed"]:
        digits = journal["issn"].replace("-", "")
        check = sum((8 - i) * int(d) for i, d in enumerate(digits[:7]))
        assert digits[7] == "0123456789X"[-check % 11], journal["name"]


def test_colab_vectors_are_reused_and_benchmark():
    run_dir = corpus.run_dir_for("2026-12-22")
    cfg = config()
    corpus.run_pipeline(run_dir, cfg, until="quality_gate")
    notebook = json.loads((ROOT / "notebooks" / "embed_colab.ipynb").read_text("utf-8"))
    namespace: dict = {}
    exec("".join(notebook["cells"][1]["source"]), namespace)
    rows = [json.loads(x) for x in (run_dir / "normalized.jsonl").read_text("utf-8").splitlines()]
    for row in rows:
        assert namespace["embed_text"](row) == embed_text(PaperRecord(**row))
        assert namespace["text_hash"](embed_text(PaperRecord(**row))) == text_hash(embed_text(PaperRecord(**row)))
    np.save(run_dir / "vectors_hash.npy", np.eye(len(rows), dtype=np.float32))
    texts = [embed_text(PaperRecord(**r)) for r in rows]
    (run_dir / "vectors_hash.json").write_text(json.dumps(
        {"model": "hash", "prefix": True, "ids": [r["paper_id"] for r in rows],
         "hashes": [text_hash(t) for t in texts]}), "utf-8")
    assert corpus.embed(run_dir, cfg)["computed"] == 0
    result = benchmark(HashEmbedder(), texts, sample=100, totals=(400,))
    assert result["n"] == 40 and result["peak_memory_mb"] > 0 and "400" in result["projected_seconds"]


def test_embed_stops_before_computing_when_new_papers_exceed_limit():
    class Counting(HashEmbedder):
        calls = 0

        def encode(self, texts):
            self.calls += 1
            return super().encode(texts)

    run_dir = corpus.run_dir_for("2026-12-22")
    embedder = Counting()
    corpus.run_pipeline(run_dir, config(embedder=embedder), until="quality_gate")
    with pytest.raises(corpus.EmbedLimit, match="40"):
        corpus.embed(run_dir, config(embedder=embedder, max_new_embeddings=39))
    assert embedder.calls == 0 and not (run_dir / "vectors_hash.npy").exists()
    assert corpus.embed(run_dir, config(embedder=embedder, max_new_embeddings=40))["computed"] == 40
    assert corpus.embed(run_dir, config(embedder=embedder, max_new_embeddings=0))["computed"] == 0  # 저장한 벡터는 세지 않는다
