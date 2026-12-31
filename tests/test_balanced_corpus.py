"""국내외, 인용 많은 논문과 최근 논문을 섞는 수집과 이어서 하는 임베딩. 네트워크 없이 돈다."""
import io
import json
import re
import urllib.parse

import numpy as np
import pytest
from test_corpus import isolated, live  # noqa: F401 - isolated는 자동으로 쓰는 고정 장치다

from paper_agent.rag import cli, corpus, sources
from paper_agent.rag.embed import HashEmbedder

DOMESTIC = [{"name": "큰 학술지", "issn": "1111-1111"}, {"name": "작은 학술지", "issn": "2222-2222"},
            {"name": "초록 없음", "issn": "3333-3333"}]
FOREIGN = [{"name": "F1", "issn": "8888-8888"}, {"name": "F2", "issn": "9999-9999"}]
HELD = {"1111-1111": 500, "2222-2222": 6, "3333-3333": 0, "8888-8888": 300, "9999-9999": 300}


def paper(number, issn, year, cited=0, refs=(), words=30):
    return {"id": f"https://openalex.org/W{number}", "doi": f"https://doi.org/10.1/x{number}", "title": f"title {number} of {issn}",
            "publication_year": year, "publication_date": f"{year}-06-01", "cited_by_count": cited,
            "primary_location": {"source": {"display_name": issn, "issn_l": issn}},
            "abstract_inverted_index": {f"word{number}x{i}": [i] for i in range(words)},
            "referenced_works": [f"https://openalex.org/W{r}" for r in refs]}


class Fake:
    """인용순 요청에는 옛 논문, sample 요청에는 최근 논문, ID 요청에는 참고문헌을 준다."""

    def __init__(self):
        self.queries = []

    def __call__(self, request, timeout=0):
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(request.full_url).query))
        self.queries.append(q)
        ids = re.search(r"openalex_id:([^,]+)", q["filter"])
        if ids:
            rows = [paper(int(i[1:]), "7777-7777", 2005) for i in ids[1].split("|")]
        else:
            issn = re.search(r"issn:([^,]+)", q["filter"])[1]
            base = int(issn[0]) * 1000
            if issn == "2222-2222":
                rows = [paper(base + i, issn, 2025 if i < 2 else 2016) for i in range(6)]
            elif "sample" in q:
                rows = [paper(base + 500 + i, issn, 2025, refs=range(90000, 90040)) for i in range(100)]
            else:
                rows = [paper(base + i, issn, 2016, cited=100 - i, words=5 if i == 0 else 30) for i in range(100)]
        return io.BytesIO(json.dumps({"results": rows}).encode())


@pytest.fixture
def journals(monkeypatch, tmp_path):
    monkeypatch.setattr(sources, "load_journals", lambda: {"catalog": [{**j, "kci": True} for j in DOMESTIC], "openalex_seed": FOREIGN})
    (tmp_path / "corpus").mkdir()
    (tmp_path / "corpus" / "coverage_summary.json").write_text(
        json.dumps([{"issn": k, "with_abstract": v} for k, v in HELD.items()]), encoding="utf-8")


def config(**changes):
    values = {"strategy": "balanced", "target": 60, "domestic": 30, "embedder": "hash", "kci": "off", "http_interval": 0,
              "opener": Fake(), "max_requests": 20}
    return corpus.CorpusConfig(**{**values, **changes})


def rows_of(run_dir):
    return [json.loads(x) for x in (run_dir / "harvest.jsonl").read_text("utf-8").splitlines()]


def test_water_fill_gives_small_journals_everything():
    assert sources.water_fill({"a": 500, "b": 6, "c": 100}, 30) == {"a": 12, "b": 6, "c": 12}
    assert sources.water_fill({"a": 2, "b": 1}, 30) == {"a": 2, "b": 1}


def test_mix_of_cited_and_recent_with_even_quotas(journals):
    run_dir, cfg = corpus.run_dir_for("2026-12-23"), config()
    corpus.harvest(run_dir, cfg)
    rows = rows_of(run_dir)
    home = [r["work"] for r in rows if r["region"] == "domestic"]
    assert len(home) == 30 and len(rows) == 60
    big = [w for w in home if "1111" in w["title"]]
    assert len(big) == 24 and sum(w["publication_year"] >= 2024 for w in big) == 12  # 절반은 최근 3년
    assert not any(w["id"].endswith("W1000") for w in home)  # 초록이 너무 짧은 논문은 고르지 않는다
    away = [r["work"] for r in rows if r["region"] == "foreign"]
    assert any(w["publication_year"] == 2005 for w in away) and any(w["publication_year"] == 2025 for w in away)
    # 초록이 100편 이하인 곳은 1회, 0편인 곳은 부르지 않는다
    calls = [q["filter"] for q in cfg.opener.queries]
    assert sum("2222" in c for c in calls) == 1 and not any("3333" in c for c in calls)
    assert all("from_publication_date:2023-12-23" in q["filter"] for q in cfg.opener.queries if "sample" in q)


def test_planned_requests_cover_the_real_ones_and_too_small_a_limit_stops_first(journals):
    cfg = config()
    plan = sources.balanced_requests(DOMESTIC, FOREIGN, HELD, 60, 30, carried=0)
    corpus.harvest(corpus.run_dir_for("2026-12-23"), cfg)
    assert len(cfg.opener.queries) <= plan["total"] == plan["domestic"] + plan["foreign_recent"] + plan["references"]
    short = config(max_requests=plan["total"] - 1)
    with pytest.raises(RuntimeError, match="모자"):
        corpus.harvest(corpus.run_dir_for("2026-12-24"), short)
    assert not short.opener.queries  # 부르기 전에 멈춘다


def test_previous_foreign_papers_are_carried_over(journals, tmp_path):
    old = corpus.run_dir_for("2026-12-22")
    old.mkdir(parents=True)
    kept = [paper(70000 + i, "6666-6666", 2010, refs=range(90000, 90005)) for i in range(5)]
    (old / "harvest.jsonl").write_text("".join(json.dumps({"source": "openalex", "work": w}) + "\n" for w in kept), "utf-8")
    run_dir = corpus.run_dir_for("2026-12-23")
    corpus.harvest(run_dir, config(carry_from="2026-12-22"))
    ids = {r["work"]["id"] for r in rows_of(run_dir) if r["region"] == "foreign"}
    assert {w["id"] for w in kept} <= ids and len(ids) == 30


def test_report_counts_regions(journals, tmp_path):
    run_dir = corpus.run_dir_for("2026-12-23")
    corpus.run_pipeline(run_dir, config())
    report = json.loads((run_dir / "report.json").read_text("utf-8"))
    assert report["by_region"] == {"domestic": 30, "foreign": 30} and live(tmp_path) == "corpus_2026-12-23"


class Stops(HashEmbedder):
    def __init__(self, after):
        super().__init__()
        self.after, self.seen = after, 0

    def encode(self, texts):
        if self.seen + len(texts) > self.after:
            raise KeyboardInterrupt
        self.seen += len(texts)
        return super().encode(texts)


def test_embedding_resumes_from_the_last_saved_chunk(journals):
    run_dir = corpus.run_dir_for("2026-12-23")
    corpus.run_pipeline(run_dir, config(), until="quality_gate")
    with pytest.raises(KeyboardInterrupt):
        corpus.embed(run_dir, config(embedder=Stops(45), embed_chunk=20))
    rest = Stops(1000)
    done = corpus.embed(run_dir, config(embedder=rest, embed_chunk=20))
    assert done["count"] == 60 and rest.seen == 20  # 40편은 저장된 것을 쓴다
    fresh = corpus.run_dir_for("2026-12-24")
    fresh.mkdir()
    (fresh / "corpus.jsonl").write_bytes((run_dir / "corpus.jsonl").read_bytes())
    corpus.embed(fresh, config(reuse=False))
    assert np.allclose(np.load(run_dir / "vectors_hash.npy"), np.load(fresh / "vectors_hash.npy"))


def test_vectors_of_an_earlier_run_are_reused(journals):
    first, second = corpus.run_dir_for("2026-12-23"), corpus.run_dir_for("2026-12-24")
    corpus.run_pipeline(first, config(), until="embed")
    second.mkdir()
    (second / "corpus.jsonl").write_bytes((first / "corpus.jsonl").read_bytes())
    assert corpus.embed(second, config())["computed"] == 0


def test_plan_command_shows_the_requests_without_network(journals, capsys):
    assert cli.main(["plan", "--strategy", "balanced", "--target", "60", "--domestic", "30"]) == 0
    shown = json.loads(capsys.readouterr().out)
    assert shown["total"] > 0 and shown["used_today"] == 0 and shown["left_today"] == 500


def test_long_texts_are_embedded_one_at_a_time_in_the_given_order():
    from paper_agent.rag.embed import BgeM3Embedder

    class Model:
        calls = []

        def encode(self, texts, batch_size, **_):
            self.calls.append((len(texts), batch_size))
            return np.array([[len(t)] for t in texts], dtype=np.float32)

    embedder = BgeM3Embedder()
    embedder._model = Model()
    assert embedder.encode(["a" * 10, "b" * 5000, "c" * 20]).ravel().tolist() == [10, 5000, 20]
    assert sorted(Model.calls) == [(1, 1), (2, 8)]
