"""검색 평가의 질의 고르기와 신뢰구간. 모델 없이 돈다."""
from evals.retrieval_eval import citation_queries, known_item_queries, split_of
from paper_agent.rag.metrics import paired_interval


def row(i, title, abstract, refs=()):
    return {"paper_id": f"p{i}", "title": title, "abstract": abstract, "references": list(refs), "language": "ko"}


def test_paired_interval_is_deterministic_and_covers_the_difference():
    low, high = paired_interval([1, 1, 0, 1] * 20, [0, 1, 0, 0] * 20)
    assert low < 0.5 < high and low > 0 and (low, high) == paired_interval([1, 1, 0, 1] * 20, [0, 1, 0, 0] * 20)
    low, high = paired_interval([1, 0] * 20, [0, 1] * 20)
    assert low < 0 < high


def test_known_item_needs_korean_in_both_title_and_abstract():
    rows = [row(1, "알고리즘 추천과 뉴스 신뢰", "이 연구는 추천을 다룬다"), row(2, "News trust", "이 연구는"), row(3, "뉴스 신뢰", "This study")]
    assert known_item_queries(rows) == [("p1", "알고리즘 추천과 뉴스 신뢰", {"p1"})]


def test_citation_queries_need_three_papers_inside_the_corpus():
    rows = [row(1, "a", "x", ["p2", "p3", "p4", "p1", "zz"]), row(2, "b", "y", ["p1", "p3"]), row(3, "c", "z"), row(4, "d", "w")]
    assert citation_queries(rows) == [("p1", "x", {"p2", "p3", "p4"})]
    assert split_of("p1") in ("dev", "test") and split_of("p1") == split_of("p1")
