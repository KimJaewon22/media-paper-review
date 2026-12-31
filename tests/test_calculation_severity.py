"""최종 추정치와 초록까지 이어지는 계산 오류는 결론의 방향이 그대로여도 중대로 둔다."""
import pytest
from test_merge import finding, run

from paper_agent.ingest.build import from_pages
from paper_agent.llm.context import load_prompt

PAGES = {1: "Abstract\nEach visitor spent 4,100 more because of the policy. We surveyed 300 people over 10 months.",
         2: "Results\nThe usual price was 9,000 and the discounted price was 5,800, a gap of 3,300 per visitor.",
         3: "Results\nThe gap of 3,300 was carried into the final estimate of 4,100 for each visitor. We excluded 24 people."}
M = from_pages(PAGES)
WRONG = "9,000에서 5,800을 빼면 3,200인데 3,300으로 적었다."
CARRIED = WRONG + " 이 값이 최종 추정치 4,100에 그대로 들어갔다."


def checked(status="supported", severity="minor", claim=CARRIED, title="차액 계산 오류", quote=(2, "a gap of 3,300 per visitor")):
    f = finding("A", quote)
    return f.model_copy(update={"claim": claim, "title": title, "severity": severity,
                                "verification": f.verification.model_copy(update={"status": status})})


def severity_of(f, items=()):
    return run(list(items), f, m=M)[0][0].severity


def test_a_carried_calculation_error_is_major_even_if_the_checker_said_minor():
    assert severity_of(checked()) == "major"


def test_the_editor_cannot_lower_it():
    item = {"source_ids": ["A"], "claim": CARRIED, "title": "차액 계산 오류", "severity": "minor"}
    assert severity_of(checked(severity="major"), [item]) == "major" and severity_of(checked(), [item]) == "major"


def test_the_abstract_number_may_come_from_the_quoted_evidence():
    assert severity_of(checked(claim=WRONG, quote=(3, "the final estimate of 4,100 for each visitor"))) == "major"


@pytest.mark.parametrize("change", [
    {"claim": WRONG},                                    # 초록 수치에 닿지 않는다
    {"claim": CARRIED.replace("3,200", "3,150")},        # 원고 수치로 확인되지 않는 계산이다
    {"claim": WRONG + " 10쪽도 확인한다."},               # 초록의 '10개월'과 우연히 겹친 짧은 수
    {"title": "표기 오류 모음"},                          # 단순 오기
    {"status": "partial"},                               # 일부만 맞는 지적
    {"claim": "300명에서 24명을 빼면 276명인데 최종 표본을 밝히지 않았다."},  # 계산 오류가 아니라 보고 누락
])
def test_other_findings_keep_the_checked_severity(change):
    assert severity_of(checked(**change)) == "minor"


def test_a_finding_that_needs_checking_is_not_raised():
    assert severity_of(checked(severity="verify")) == "verify"


@pytest.mark.parametrize("name", ["verify", "recheck", "edit"])
def test_prompts_state_the_rule(name):
    assert "최종 추정치나 초록의 수치가 바뀌는 계산 오류" in load_prompt(name)


def test_only_the_calculation_part_of_a_split_finding_is_raised():
    f = checked(quote=(2, "a gap of 3,300 per visitor"))
    f.evidence.append(f.evidence[0].model_copy(update={"page": 3, "quote": "We excluded 24 people."}))
    out, _ = run([{"source_ids": ["A"], "claim": CARRIED, "title": "차액 계산 오류", "priority": 1, "quotes": ["a gap of 3,300 per visitor"]},
                  {"source_ids": ["A"], "claim": "24명을 뺀 이유가 없다.", "title": "제외 이유 없음", "priority": 2,
                   "quotes": ["We excluded 24 people."]}], f, m=M)
    assert [x.severity for x in out] == ["major", "minor"]
