"""재순위: 끄면 기존 결과 그대로, 켜면 순서만 바꾸고, 실패하면 끈 결과로 돌아간다. 실제 모델을 쓰지 않는다."""
import logging
import sys
import types
from types import SimpleNamespace

import numpy as np
import pytest

from paper_agent import settings
from paper_agent.ingest.build import from_pages
from paper_agent.rag import rerank as rerank_module
from paper_agent.rag import retriever as module
from paper_agent.rag.embed import HashEmbedder
from paper_agent.rag.exclude import Known
from paper_agent.rag.retriever import MAX_LIT, Retriever, front_queries

TITLE = "News Use and Political Trust among Adolescents: A Longitudinal Study"
CITED = "Television Viewing Habits: Civic Participation of Older Adults"
ABSTRACT = "This study examines how news use among adolescents relates to political trust over time. " * 5
MANUSCRIPT = from_pages({1: f"{TITLE}\nAbstract\n{ABSTRACT}\nKeywords: news", 2: f"Introduction\nAs shown in {CITED}, it matters."})
CLAIMS = [{"id": "K1", "claim": "c", "query_en": "alpha beta"}]


def record(i, title=None):
    return {"paper_id": f"p{i}", "title": title or f"item{i}", "abstract": "zzz", "year": 2020, "journal": "J",
            "source": "s", "authors": [], "doi": ""}


def build(queries, cosines, titles=None, reranker=None):
    """cosines[q][d]가 q번째 질의와 d번째 문헌의 코사인이 되도록 문헌 벡터를 푼다."""
    embedder = HashEmbedder()
    target = np.array(cosines, dtype=np.float64)
    vectors = np.linalg.lstsq(embedder.encode(queries).astype(np.float64), target, rcond=None)[0].T
    rows = [record(i, (titles or {}).get(i)) for i in range(target.shape[1])]
    return Retriever(rows, vectors, embedder, reranker)


def falling(n):
    return [0.90 - 0.005 * i for i in range(n)]


class Fake:
    """제목(또는 (질의, 제목))별 점수. 받은 쌍을 남긴다."""

    def __init__(self, table=None):
        self.table, self.pairs = table or {}, []

    def score(self, pairs):
        self.pairs += pairs
        titles = [(q, d.split("\n")[0]) for q, d in pairs]
        return [self.table.get((q, t), self.table.get(t, 0.0)) for q, t in titles]

    @property
    def titles(self):
        return {d.split("\n")[0] for _, d in self.pairs}


def ids(out, claim="K1"):
    return [h["paper_id"] for h in out["claims"][claim]]


def run(kind, reranker, n=40):
    queries = ["alpha beta"] if kind == "claims" else front_queries(MANUSCRIPT)
    r = build(queries, [falling(n)], reranker=reranker)
    out = r.for_claims(CLAIMS, MANUSCRIPT) if kind == "claims" else r.for_manuscript(MANUSCRIPT)
    return r, out


KINDS = [("claims", "K1", 5), ("manuscript", "manuscript", MAX_LIT)]


class Point:
    def __init__(self, i):
        self.payload = {**record(i), "source": "kci", "source_id": str(i), "license": "x", "collected_at": "2026-01-01"}
        self.vector = [1.0, 0.0]


class FakeStore:
    def __init__(self, *_):
        self.client = SimpleNamespace(scroll=lambda *a, **k: ([Point(1), Point(0)], None))

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def live(self):
        return "live"


def forbid_cross_encoder(monkeypatch, error=None):
    calls = []

    def cross_encoder(*args, **kwargs):
        calls.append(kwargs)
        raise error or AssertionError("CrossEncoder를 부르면 안 됩니다")

    fake = types.ModuleType("sentence_transformers")
    fake.CrossEncoder = cross_encoder
    monkeypatch.setitem(sys.modules, "sentence_transformers", fake)
    return calls


def patch_load(monkeypatch, tmp_path):
    monkeypatch.setattr(module, "_cached", None)
    monkeypatch.setattr(module, "Store", FakeStore)
    monkeypatch.setattr(module, "work_dir", lambda: tmp_path)
    monkeypatch.setattr(module, "make_embedder", lambda name: HashEmbedder())


def test_default_is_off_and_loading_never_builds_the_model(monkeypatch, tmp_path):
    assert settings.RERANK is False and rerank_module.make_reranker() is None
    patch_load(monkeypatch, tmp_path)
    calls = forbid_cross_encoder(monkeypatch)

    def never(*_, **__):
        raise AssertionError("꺼져 있으면 만들지 않습니다")

    monkeypatch.setattr(rerank_module, "BgeReranker", never)
    loaded = module.load_retriever()
    assert loaded.reranker is None and calls == []


def test_turning_it_on_builds_the_reranker_without_loading_the_model(monkeypatch, tmp_path):
    patch_load(monkeypatch, tmp_path)
    calls = forbid_cross_encoder(monkeypatch)
    monkeypatch.setattr(settings, "RERANK", True)
    loaded = module.load_retriever()
    assert isinstance(loaded.reranker, rerank_module.BgeReranker) and loaded.reranker._model is None and calls == []


@pytest.mark.parametrize("kind,claim,size", KINDS)
def test_off_keeps_the_search_order(kind, claim, size):
    r, out = run(kind, None)
    assert ids(out, claim) == [f"p{i}" for i in range(size)] and r.rerank_failures == 0
    assert [h["score"] for h in out["claims"][claim]] == [round(c, 3) for c in falling(size)]


@pytest.mark.parametrize("kind,claim,size", KINDS)
def test_on_reorders_only_the_first_thirty(kind, claim, size):
    fake = Fake({"item30": 100.0, "item29": 9.0, "item11": 8.0, "item1": 7.0})
    r, out = run(kind, fake)
    assert r.candidates == 30 and len(fake.pairs) == 30 and fake.titles == {f"item{i}" for i in range(30)}
    rest = [f"p{i}" for i in (0, 2, 3, 4, 5, 6, 7)]
    assert ids(out, claim) == ["p29", "p11", "p1", *rest][:size]  # 동점은 원래 순서
    assert out["claims"][claim][0]["score"] == round(falling(30)[29], 3) and r.rerank_failures == 0


def test_two_queries_use_the_best_score_per_paper():
    table = {("alpha beta", "item0"): 0.9, ("alpha beta", "item1"): 0.6, ("gamma delta", "item1"): 0.6,
             ("gamma delta", "item2"): 0.8}
    fake = Fake(table)
    r = build(["alpha beta", "gamma delta"], [[0.9, 0.8, 0.7], [0.9, 0.8, 0.7]], reranker=fake)
    out = r.for_claims([{"id": "K1", "claim": "c", "query_en": "alpha beta", "query_ko": "gamma delta"}], MANUSCRIPT)
    assert ids(out) == ["p0", "p2", "p1"] and len(fake.pairs) == 6


@pytest.mark.parametrize("kind", ["claims", "manuscript"])
def test_floor_and_own_paper_stay_out_and_fields_do_not_change(kind):
    query = "alpha beta" if kind == "claims" else front_queries(MANUSCRIPT)[0]
    cosines, titles = [0.90, 0.80, 0.70, 0.60, 0.54], {0: TITLE, 2: CITED, 4: "belowfloor"}
    assert Known(MANUSCRIPT).own(record(0, TITLE)) and not Known(MANUSCRIPT).own(record(2, CITED))
    fake = Fake({TITLE: 100.0, "belowfloor": 100.0, "item3": 3.0, CITED: 2.0, "item1": 1.0})
    hits = []
    for reranker in (None, fake):
        r = build([query], [cosines], titles, reranker)
        out = r.for_claims(CLAIMS, MANUSCRIPT) if kind == "claims" else r.for_manuscript(MANUSCRIPT)
        hits.append(out["claims"]["K1" if kind == "claims" else "manuscript"])
    off, on = hits
    assert [h["paper_id"] for h in off] == ["p1", "p2", "p3"] and [h["paper_id"] for h in on] == ["p3", "p2", "p1"]
    assert fake.titles == {"item1", CITED, "item3"}
    assert {h["paper_id"]: h for h in on} == {h["paper_id"]: h for h in off}
    assert [h["already_cited"] for h in off] == [False, True, False] and [h["score"] for h in off] == [0.8, 0.7, 0.6]


class Broken:
    def __init__(self, kind):
        self.kind = kind

    def score(self, pairs):
        if self.kind == "error":
            raise RuntimeError(f"{pairs[0]} {ABSTRACT}")
        if self.kind == "short":
            return [1.0] * (len(pairs) - 1)
        if self.kind == "long":
            return [1.0] * (len(pairs) + 1)
        return [*range(len(pairs) - 1), float(self.kind)]


FAILURES = [("error", "RuntimeError"), ("short", "ValueError"), ("long", "ValueError"), ("nan", "ValueError"),
            ("inf", "ValueError"), ("missing", "OSError")]


def broken(kind, monkeypatch):
    if kind != "missing":
        return Broken(kind), None
    calls = forbid_cross_encoder(monkeypatch, OSError(f"not cached: alpha beta {ABSTRACT}"))
    return rerank_module.BgeReranker(), calls


def assert_quiet_log(caplog, name, queries):
    assert name in caplog.text
    for secret in (*queries, "item", "zzz", "adolescents", TITLE):
        assert secret not in caplog.text


@pytest.mark.parametrize("kind,claim,size", KINDS)
@pytest.mark.parametrize("failure,name", FAILURES)
def test_failure_returns_exactly_the_off_result(kind, claim, size, failure, name, monkeypatch, caplog):
    _, off = run(kind, None)
    reranker, calls = broken(failure, monkeypatch)
    with caplog.at_level(logging.WARNING):
        r, out = run(kind, reranker)
    assert out == off and len(out["claims"][claim]) == size and r.rerank_failures == 1
    assert_quiet_log(caplog, name, ["alpha beta", *front_queries(MANUSCRIPT)])
    if calls is not None:
        assert calls and calls[0]["local_files_only"] is True


@pytest.mark.parametrize("failure,name", FAILURES)
def test_failure_does_not_refill_filtered_places(failure, name, monkeypatch, caplog):
    # item0, item1은 낱말이 겹쳐 앞에 오지만 하한 미달, item2는 원고 자신이라 앞 5편 중 2편만 남는다
    titles = {0: "alpha one", 1: "alpha two", 2: TITLE}
    cosines = [0.50, 0.49, *falling(10)]
    claims = [*CLAIMS, {"id": "K2", "claim": "c", "query_en": "alpha beta"}]
    off = build(["alpha beta"], [cosines], titles).for_claims(claims, MANUSCRIPT)
    assert ids(off) == ["p3", "p4"]
    reranker, _ = broken(failure, monkeypatch)
    r = build(["alpha beta"], [cosines], titles, reranker)
    with caplog.at_level(logging.WARNING):
        assert r.for_claims(claims, MANUSCRIPT) == off
    assert r.rerank_failures == 2
    assert_quiet_log(caplog, name, ["alpha beta"])
    working = build(["alpha beta"], [cosines], titles, Fake())
    assert len(working.for_claims(claims, MANUSCRIPT)["claims"]["K1"]) == 5  # 켜면 6위 밖의 통과 문헌이 올라온다


def test_fallback_choice_is_the_same_when_on():
    # item0(0.60)은 낱말이 겹치는 5편에 밀려 6위다. 앞 5편의 최고 점수는 0.50이라 예비 질의를 쓴다
    titles = {i: f"alpha {i}" for i in range(1, 6)}
    main = [0.60, 0.50, 0.49, 0.48, 0.47, 0.46, 0.0, 0.0, 0.0]
    again = [0.0] * 6 + [0.80, 0.75, 0.70]
    claims = [{**CLAIMS[0], "fallback_query": "gamma delta"}]
    fake = Fake({"item8": 1.0})
    off_r, on_r = (build(["alpha beta", "gamma delta"], [main, again], titles, x) for x in (None, fake))
    order, _ = off_r.rank("alpha beta", off_r.embedder.encode(["alpha beta"])[0])
    assert order.index(0) == 5
    assert ids(off_r.for_claims(claims, MANUSCRIPT)) == ["p6", "p7", "p8"]
    assert ids(on_r.for_claims(claims, MANUSCRIPT)) == ["p8", "p6", "p7"]
    assert {q for q, _ in fake.pairs} == {"gamma delta"}


@pytest.mark.parametrize("kind,claim,size", KINDS)
def test_both_searches_go_through_retriever_rerank(kind, claim, size, monkeypatch):
    seen, real = [], Retriever.rerank

    def spy(self, queries, pool, default, keep):
        seen.append(keep)
        return real(self, queries, pool, default, keep)

    monkeypatch.setattr(Retriever, "rerank", spy)
    run(kind, Fake())
    assert seen == [size]
