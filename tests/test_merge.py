"""겹침과 묶음: 편집 결과를 합치는 코드와 프롬프트."""
from types import SimpleNamespace

import pytest

from paper_agent.graph.finalize import cap_steps, merge
from paper_agent.graph.schemas import EditItem
from paper_agent.ingest.build import from_pages
from paper_agent.llm.context import load_prompt
from paper_agent.schema import Evidence, Finding, Fix

PAGES = {1: "Abstract\nThe cost rose by a large amount for every visitor in the sample. The order was wrong.",
         2: "Method\nThe table shows that two groups were compared across all regions of the country."}
M = from_pages(PAGES)
LONG = "The cost rose by a large amount for every visitor in the sample."
SHORT = "rose by a large amount for every"
OTHER = "two groups were compared across all regions"
FOUR = "1) 첫째 일을 한다. 2) 식 (1)과 (2)의 단위를 2.771로 고친다. 3) 셋째 일을 한다. 4) 넷째 일을 한다. 5) 다섯째."


def finding(i, *quotes, action="고친다"):
    return Finding(id=i, claim=f"claim {i}", severity="major", evidence=[Evidence(page=p, quote=q) for p, q in quotes],
                   fix=Fix(action=action))


def run(items, *findings, m=M):
    edited = SimpleNamespace(items=[EditItem(**x) for x in items])
    return merge(edited, {f.id: f for f in findings}, m, set())


def quotes(f):
    return [(e.page, e.quote) for e in f.evidence]


def test_short_quote_inside_another_on_the_same_page_is_dropped():
    out, _ = run([{"source_ids": ["A", "B"], "claim": "c"}], finding("A", (1, LONG), (2, OTHER)), finding("B", (1, SHORT), (1, LONG)))
    assert quotes(out[0]) == [(1, LONG), (2, OTHER)]


def test_leftover_findings_are_pruned_and_capped_too():
    out, _ = run([], finding("A", (1, SHORT), (1, LONG), action=FOUR))
    assert quotes(out[0]) == [(1, LONG)] and "4)" not in out[0].fix.action


def test_the_same_words_on_another_page_are_kept():
    out, _ = run([], finding("A", (1, SHORT), (2, SHORT)))
    assert quotes(out[0]) == [(1, SHORT), (2, SHORT)]


@pytest.mark.parametrize("text", [FOUR, FOUR.replace("1) ", "① ").replace("2) ", "② ").replace("3) ", "③ ").replace("4) ", "④ ")])
def test_fix_is_cut_to_three_steps(text):
    out = cap_steps(text)
    assert out.endswith("셋째 일을 한다.") and "넷째" not in out and "식 (1)과 (2)의 단위를 2.771로" in out


def test_text_without_numbered_steps_is_untouched():
    for text in ("식 (1)과 (2)의 단위를 붙인다. 표 4) 참고.", "1) 하나 2) 둘", "2018년 4) 주를 지운다"):
        assert cap_steps(text) == text


def test_one_source_can_be_split_with_its_own_quotes():
    source = finding("D", (1, LONG), (2, OTHER))
    out, removed = run([{"source_ids": ["D"], "claim": "금액", "priority": 1, "quotes": [LONG]},
                        {"source_ids": ["D"], "claim": "비교 집단", "priority": 2, "quotes": [OTHER]}], source)
    assert [f.claim for f in out] == ["금액", "비교 집단"] and [quotes(f) for f in out] == [[(1, LONG)], [(2, OTHER)]]
    assert removed == []


def test_reuse_without_a_matching_quote_is_refused_and_invented_quotes_are_ignored():
    source = finding("D", (1, LONG))
    out, removed = run([{"source_ids": ["D"], "claim": "하나", "priority": 1, "quotes": ["made up words here"]},
                        {"source_ids": ["D"], "claim": "둘", "priority": 2}], source)
    assert [f.claim for f in out] == ["하나"] and quotes(out[0]) == [(1, LONG)] and len(removed) == 1


@pytest.mark.parametrize("name", ["edit", "quick_extra", "review_common"])
def test_prompts_ask_to_separate_causes_and_gather_typos(name):
    text = load_prompt(name)
    assert "원인이 다른" in text and "표기 오류 모음" in text


def test_edit_and_quick_prompts_limit_the_steps():
    assert "3단계" in load_prompt("edit") and "3단계" in load_prompt("quick_extra") and '"quotes"' in load_prompt("edit")
    assert "원인이 다른" not in load_prompt("single")


def contradiction(i, *quotes):
    return finding(i, *quotes).model_copy(update={"contradicts_limitation": True, "author_acknowledged": True})


def test_merging_with_a_contradiction_keeps_its_two_quotes_and_only_the_chosen_ones_of_the_rest():
    limit, over = (1, "The order was wrong."), (2, "across all regions of the country.")
    sample = finding("M", (1, LONG), (2, OTHER))
    out, _ = run([{"source_ids": ["M", "D"], "claim": "표본", "quotes": [LONG]}], sample, contradiction("D", limit, over))
    assert quotes(out[0]) == [limit, over, (1, LONG)] and out[0].contradicts_limitation


def test_a_source_already_used_can_be_shared_with_a_contradiction():
    limit, over = (1, "The order was wrong."), (2, "across all regions of the country.")
    sample = finding("M", (1, LONG), (2, OTHER))
    out, _ = run([{"source_ids": ["M"], "claim": "비교", "priority": 1, "quotes": [OTHER]},
                  {"source_ids": ["M", "D"], "claim": "표본", "priority": 2, "quotes": [LONG]}], sample, contradiction("D", limit, over))
    assert [quotes(f) for f in out] == [[(2, OTHER)], [limit, over, (1, LONG)]]


def test_edit_prompt_merges_what_one_revision_solves():
    text = load_prompt("edit")
    assert "한 번 고쳐서 함께 풀리면" in text and "근거가 되는 표나 분석이 다르면" in text
    assert "다른 지적과 합치지 않으며" not in text and "원인이 같은 지적이 있으면 합친다" in text
