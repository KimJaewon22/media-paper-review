"""LLM 없이 원고의 제목과 초록으로 문헌을 찾는다."""
import numpy as np

from paper_agent.ingest.build import from_pages
from paper_agent.rag import retriever as module
from paper_agent.rag.retriever import MAX_LIT, Retriever, front_queries

KO = "이 연구는 청소년의 뉴스 이용이 정치 신뢰에 미치는 영향을 살펴보았다. " * 8
EN = "This study examines how news use among adolescents relates to political trust over time. " * 5
TITLE_KO, TITLE_EN = "청소년의 뉴스 이용과 정치 신뢰의 관계에 대한 종단 연구", "News Use and Political Trust among Adolescents: A Longitudinal Study"


def test_korean_and_english_abstracts_become_two_queries():
    refs = "참고문헌\nKim, A. (2020). A paper. Journal.\nAbstract | Google Scholar " + "x " * 200
    m = from_pages({1: f"{TITLE_KO}\n국문초록\n{KO}\n주제어: 뉴스, 신뢰\n서론", 2: "본문", 3: refs, 4: f"{TITLE_EN}\nAbstract\n{EN}\nKeywords: news, trust"})
    ko, en = front_queries(m)[::-1]
    assert ko.startswith(TITLE_KO) and "주제어" not in ko and en.startswith(TITLE_EN) and "Keywords" not in en


def test_without_a_heading_the_first_page_is_used():
    assert front_queries(from_pages({1: f"{TITLE_EN}\n{EN}\nKEYWORDS\nnews, trust", 2: "x"}))[0].startswith(TITLE_EN)


def record(i, title):
    return {"paper_id": f"p{i}", "title": title, "abstract": "a", "year": 2020, "journal": "J", "source": "s", "authors": [], "doi": ""}


class Fixed:
    def encode(self, texts):
        return np.array([[1.0, 0.0]] * len(texts), dtype=np.float32)


def test_own_paper_and_low_scores_are_dropped_before_the_cut(monkeypatch):
    near, far = [0.8, 0.6], [0.5, 0.866]
    rows = [record(0, TITLE_EN)] + [record(i, f"Another study number {i}") for i in range(1, 11)] + [record(11, "Far away")]
    r = Retriever(rows, np.array([[1.0, 0.0]] + [near] * 10 + [far]), Fixed())
    out = r.for_manuscript(from_pages({1: f"{TITLE_EN}\nAbstract\n{EN}\nKeywords: news", 2: "x"}))
    hits = out["claims"]["manuscript"]
    assert out["status"] == "ok" and len(hits) == MAX_LIT and not {"p0", "p11"} & {h["paper_id"] for h in hits}
    assert all(h["score"] == 0.8 and h["already_cited"] is False for h in hits) and module.MIN_SCORE == 0.55
