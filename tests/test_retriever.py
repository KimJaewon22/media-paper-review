import numpy as np

from paper_agent.ingest.build import from_pages
from paper_agent.rag.bm25 import BM25, kiwi_tokens, rrf, whitespace_tokens
from paper_agent.rag.metrics import mrr, ndcg_at, recall_at
from paper_agent.rag.retriever import BM25_WEIGHT, Retriever


def test_kiwi_finds_words_with_particles():
    docs = ["알고리즘이 뉴스 이용을 바꾼다", "알고리즘의 편향", "드라마 시청률"]
    assert len(BM25(docs, whitespace_tokens).search("알고리즘")) == 0
    assert {i for i, _ in BM25(docs, kiwi_tokens).search("알고리즘")} == {0, 1}


def test_metrics_and_rrf():
    assert recall_at(["a", "b", "c"], {"a", "z"}) == .5 and mrr(["x", "a"], {"a"}) == .5
    assert ndcg_at(["a", "b"], {"a", "b"}) == 1
    assert rrf([[1, 2], [2, 3]])[0] == 2


class Embed:
    name = "fake"

    def __init__(self):
        self.calls = 0

    def encode(self, texts):
        self.calls += 1
        return np.array([[1, 0] if "trust" in t else [0, 1] if "game" in t else [-1, 0] for t in texts], dtype=float)


def record(i, title, abstract="x"):
    return {"paper_id": f"p{i}", "title": title, "abstract": abstract, "year": 2020, "journal": "J", "source": "openalex",
            "authors": []}


def test_for_claims_marks_cited_and_uses_fallback_once():
    records = [record(1, "Algorithmic news and trust in media institutions"), record(2, "Video game motives among young players")]
    embed = Embed()
    r = Retriever(records, np.array([[1, 0], [0, 1.0]]), embed)
    m = from_pages({1: "A study", 2: "References\nKim, J. (2020). Algorithmic news and trust in media institutions. J, 1."})
    out = r.for_claims([{"id": "K1", "claim": "c", "query_en": "trust in news"},
                        {"id": "K2", "claim": "c", "query_en": "zzz", "fallback_query": "game"}], m)
    assert out["claims"]["K1"][0]["paper_id"] == "p1" and out["claims"]["K1"][0]["already_cited"]
    assert out["claims"]["K2"][0]["paper_id"] == "p2" and not out["claims"]["K2"][0]["already_cited"]
    assert embed.calls == 1 and "2편" in out["scope"]


def test_rrf_weights():
    assert rrf([[1, 2], [2, 1]], weights=[1.0, 0.25])[0] == 1  # 비중이 작은 순위는 앞 순위를 뒤집지 못한다
    assert rrf([[1], [2]], weights=[1.0, 0.0]) == [1]  # 비중 0이면 후보도 더하지 않는다


def test_rank_uses_the_app_weight_by_default():
    class Embed:
        name = "fake"

    records = [{"title": "alpha", "abstract": "news"}, {"title": "beta", "abstract": "trust trust"}]
    found = Retriever(records, np.array([[1, 0], [0, 1.0]]), Embed())
    vector = np.array([1.0, 0.0])
    assert found.rank("trust", vector)[0] == found.rank("trust", vector, BM25_WEIGHT)[0]
    assert found.rank("trust", vector, 0.0)[0][0] == 0
