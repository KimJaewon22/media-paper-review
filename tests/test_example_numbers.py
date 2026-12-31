"""수정 예시의 수치: 원고 수치로 다시 계산되는 값은 남기고, 근거가 없는 수치만 비운다."""
import json

import pytest
from test_merge import finding, run

from paper_agent.api.app import STATIC
from paper_agent.graph.finalize import check_example
from paper_agent.ingest.build import from_pages
from paper_agent.report.render import blocks

PAGES = {1: "Abstract\nThe cost was 9,000 and 5,800, a gap of 3,300. The total was 20,000. In 2018 we saw 0.2138 more over 9 days.",
         2: "Method\nOf the 335 people, 148 agreed. Groups had 412 and 77 members."}
M = from_pages(PAGES)
CLAIM = "9,000에서 5,800을 빼면 3,200인데 3,300으로 적었고 이 값이 20,000에 들어갔다."


def test_values_recomputed_from_the_manuscript_are_kept_and_marked():
    text, note = check_example("The gap is 3,200 and the total is 16,800.", M, CLAIM)
    assert text == "The gap is 3,200 and the total is 16,800."
    assert "재계산 값, 원자료로 확인" in note and "3,200" in note and "16,800" in note and "20,000" not in note


def test_products_and_percentages_are_compared_at_the_written_precision():
    assert check_example("about 1.92 in total", M, "0.2138을 9일로 누적한다")[0] == "about 1.92 in total"
    assert check_example("44.2% agreed", M, "335명 중 148명이다")[0] == "44.2% agreed"
    assert check_example("about 1.93 in total", M, "0.2138을 9일로 누적한다")[0] == "about [  ] in total"


def test_only_the_unsupported_number_is_blanked():
    text, note = check_example("The gap is 3,200 (61.4%) of 412.", M, CLAIM)
    assert text == "The gap is 3,200 ([  ]%) of 412." and "61.4" in note and "[  ]" in note


def test_numbers_elsewhere_in_the_manuscript_are_not_combined():
    # 412-148=264처럼 지적과 상관없는 수치끼리 우연히 맞는 값은 재계산으로 보지 않는다
    assert check_example("We kept 264 people.", M, CLAIM)[0] == "We kept [  ] people."
    assert check_example("We kept 413 people.", M, "412명과 1명")[0] == "We kept [  ] people."


def test_years_are_never_treated_as_recomputed():
    assert check_example("Kim (2007) agrees.", M, "2018년의 11개 항목")[0] == "Kim ([  ]) agrees."


def test_an_unsupported_number_in_the_claim_is_not_an_operand():
    assert check_example("The total is 13,000.", M, "20,000에서 7,000을 뺀다")[0] == "The total is [  ]."


def test_the_note_is_shown_and_the_example_is_not_counted_as_a_removed_finding():
    source = finding("A", (1, "The total was 20,000."))
    out, removed = run([{"source_ids": ["A"], "claim": CLAIM, "example_text": "It was 777."}], source, m=M)
    assert out[0].fix.example_text == "It was [  ]." and "777" in out[0].fix.example_note and removed == []
    leftover = source.model_copy(update={"fix": source.fix.model_copy(update={"example_text": "It was 777."})})
    out, removed = run([], leftover, m=M)
    assert out[0].fix.example_text == "It was [  ]." and "777" in out[0].fix.example_note and removed == []
    report = {"findings": [json.loads(out[0].model_dump_json())]}
    assert any("777" in b[1] for b in blocks(report)) and "example_note" in (STATIC / "app.js").read_text(encoding="utf-8")


SECTIONED = from_pages({1: PAGES[1], 2: PAGES[2] + " See section 3.2.1, accepted 2020.6.10."})


def test_section_numbers_and_dates_do_not_stop_the_report():
    source = finding("A", (2, "See section 3.2.1, accepted 2020.6.10."), (1, "The cost was 9,000 and 5,800")).model_copy(
        update={"claim": CLAIM + " 1.2.3절도 본다.", "severity": "minor"})
    source.verification.status = "supported"
    out, _ = run([], source, m=SECTIONED)
    assert out[0].fix.example_text == ""


def test_a_date_among_the_operands_does_not_blank_a_correct_value():
    text, _ = check_example("The gap is 3,200 in 1.2.3.", SECTIONED, CLAIM, "See section 3.2.1, accepted 2020.6.10.")
    assert text == "The gap is 3,200 in [  ]."


@pytest.mark.parametrize("text", [
    "95% CI", "95% CI는 겹친다.", "95%CI", "90% confidence interval", "95% Confidence Intervals",
    "99% 신뢰구간", "95% 신뢰 구간", "95% 부트스트랩 신뢰구간", "95% bootstrap CI", "95%의 신뢰수준",
    "신뢰수준 90%", "신뢰수준은 95%로 정했다.", "confidence level of 99%", "CI(95%)",
])
def test_the_confidence_level_is_not_blanked(text):
    assert check_example(text, M) == (text, "")


@pytest.mark.parametrize("text, expected", [
    ("95% of respondents", "[  ]% of respondents"),
    ("95명이 답했다.", "[  ]명이 답했다."),
    ("61.4% CI", "[  ]% CI"),
    ("신뢰도 95%", "신뢰도 [  ]%"),
    ("95% CIRCLE", "[  ]% CIRCLE"),
    ("95% CI [0.12, 0.34]", "95% CI [[  ], [  ]]"),
])
def test_other_numbers_near_a_confidence_interval_are_still_blanked(text, expected):
    assert check_example(text, M)[0] == expected
