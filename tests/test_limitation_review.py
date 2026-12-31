"""저자가 밝힌 한계의 처리: 되풀이는 빼고, 결론과의 모순은 남기고, 지금 풀 수 있는 것은 따로 싣는다. 두 검토 방식에 똑같이 적용한다."""
import io
from datetime import date

import pytest
from docx import Document
from test_api import STATIC

from paper_agent.graph.build import run_review
from paper_agent.graph.quick import run_quick
from paper_agent.ingest.build import from_pages
from paper_agent.llm.context import load_prompt
from paper_agent.llm.fake import FakeBackend
from paper_agent.report.docx_export import to_docx
from paper_agent.report.render import blocks, to_html
from paper_agent.report.share import build as build_share

LIMIT = "We recruited students at a single university, so the results may not apply to other adults."
LIMIT_2 = "We did not examine whether age changed the association between use and trust."
LIMIT_3 = "The design was cross-sectional and cannot establish the direction of the effect over time."
OVER = "These results show that social media use lowers trust among all adults in the country."
DATA = "We measured age, gender, and daily use in minutes for all 412 respondents."
RATE = "Respondents were recruited through a campus mailing list in May."
PAGES = {1: "Abstract\nWe study use and trust.\nIntroduction\nTrust matters for democracy and for news.",
         2: f"Method\n{RATE}\n{DATA}", 3: "Results\nUse was related to trust in the sample.",
         4: f"Discussion\n{OVER}\nLimitations\n{LIMIT} {LIMIT_2} {LIMIT_3}\nFunding\nNone."}

DAY = date(2026, 12, 24)


def finding(quote, page, claim):
    return {"category": "sampling", "severity": "major", "title": claim, "claim": claim, "fix": {"action": "고친다"},
            "evidence": [{"page": page, "quote": quote}], "author_acknowledged": True}


def verdict(**kw):
    return {"id": "X", "status": "supported", "severity": "major", "reason": "확인"} | kw


def review(mode, tmp_path, found, verdicts, limitations=()):
    """지적과 판정을 두 방식의 답 형식에 맞춰 넣고 (보고서, 부른 단계)를 돌려준다."""
    prefix = "A" if mode == "quick" else "M"
    rows = [v | {"id": f"{prefix}{i}"} for i, v in enumerate(verdicts, 1)]
    fake = FakeBackend({
        "single": {"summary": "S", "findings": found}, "analyze": {"title": "T"}, "review_theory": {"findings": []},
        "review_methods": {"findings": found}, "review_media": {"findings": []},
        "verify": {"verdicts": rows, "limitations": list(limitations)}, "edit": {"overall": "총평", "items": []}})
    runner = run_quick if mode == "quick" else run_review
    return runner(from_pages(PAGES), tmp_path / "run", fake), [c["stage"] for c in fake.calls]


both = pytest.mark.parametrize("mode", ["quick", "precise"])


@both
def test_repeated_limitation_is_removed_with_its_page_and_quote(mode, tmp_path):
    report, stages = review(mode, tmp_path, [finding(RATE, 2, "학생 표본이라 일반화하기 어렵다")],
                            [verdict(limitation="repeats", limitation_quote=LIMIT)])
    assert report["findings"] == []
    row = report["removed"][0]
    assert row["page"] == 4 and row["quote"] == LIMIT and row["kind"] == "author_limitation"
    text = " ".join(b[1] for b in blocks(report))
    assert LIMIT in text and "저자가 이미 밝힌 한계" in text and "4쪽" in text
    assert stages.count("verify") == 1 and "recheck" not in stages


@both
def test_repeat_needs_a_real_limitation_quote(mode, tmp_path):
    for i, quote in enumerate(["", "We admit that this sample is tiny and biased.", RATE]):  # 없음, 지어냄, 한계가 아닌 문장
        report, _ = review(mode, tmp_path / str(i), [finding(RATE, 2, "모집 경로의 편향")],
                           [verdict(limitation="repeats", limitation_quote=quote)])
        assert [f["claim"] for f in report["findings"]] == ["모집 경로의 편향"]
        assert not report["findings"][0]["author_acknowledged"] and not report["findings"][0]["contradicts_limitation"]


@both
def test_conclusion_beyond_the_limitation_is_kept_as_a_contradiction(mode, tmp_path):
    report, _ = review(mode, tmp_path, [finding(RATE, 2, "학생 표본이다")], [verdict(
        limitation="contradicts", limitation_quote=LIMIT, overclaim_quote=OVER, corrected_claim="한계 절과 논의가 서로 어긋난다",
        corrected_title="한계와 어긋나는 일반화")])
    kept = report["findings"][0]
    assert kept["claim"] == "한계 절과 논의가 서로 어긋난다" and kept["title"] == "한계와 어긋나는 일반화"
    assert [e["quote"] for e in kept["evidence"]] == [LIMIT, OVER] and kept["contradicts_limitation"]
    assert kept["severity"] == "major" and report["removed"] == []


@both
def test_contradiction_without_a_valid_overclaim_is_a_repeat(mode, tmp_path):
    # 지어낸 문장, 방법 절의 문장, 한계 문장 자신은 "결론의 단정"이 될 수 없다
    for i, quote in enumerate(["This proves everything about all adults.", DATA, LIMIT_2]):
        report, _ = review(mode, tmp_path / str(i), [finding(RATE, 2, "학생 표본이다")],
                           [verdict(limitation="contradicts", limitation_quote=LIMIT, overclaim_quote=quote)])
        assert report["findings"] == [] and report["removed"][0]["quote"] == LIMIT


@both
def test_similar_but_different_problem_is_kept(mode, tmp_path):
    report, _ = review(mode, tmp_path, [finding(RATE, 2, "응답률을 보고하지 않았다")], [verdict(limitation="none")])
    kept = report["findings"][0]
    assert kept["claim"] == "응답률을 보고하지 않았다" and kept["severity"] == "major" and not kept["author_acknowledged"]
    assert not any("한계" in b[1] and "F1" in b[1] for b in blocks(report))


def solvable(quote, kind, **kw):
    return {"quote": quote, "kind": kind, "basis": [{"page": 2, "quote": DATA}], "basis_note": "나이 변수를 이미 재었다",
            "data_confirmed": True, "method": "나이 상호작용 항을 넣어 다시 분석한다", "effort": "low",
            "example_text": "We tested age among 412 respondents and found b = 0.77."} | kw


@both
def test_only_solvable_limitations_are_listed_apart_from_findings(mode, tmp_path):
    report, stages = review(mode, tmp_path, [finding(RATE, 2, "응답률을 보고하지 않았다")], [verdict()], [
        solvable(LIMIT, "small_data", basis=[], data_confirmed=False, method="다른 대학 자료를 더한다"),
        solvable(LIMIT_3, "new_study"), solvable(LIMIT_2, "now"), solvable("made up limitation sentence here", "now")])
    items = report["solvable_limitations"]
    assert [(x["kind"], x["limitation"], x["page"]) for x in items] == [("now", LIMIT_2, 4), ("small_data", LIMIT, 4)]
    first, second = items
    assert first["basis"] == [{"page": 2, "quote": DATA}] and not first["conditional"] and "severity" not in first
    assert "412" in first["example_text"] and "0.77" not in first["example_text"] and "[  ]" in first["example_text"]
    assert second["conditional"] and len(report["findings"]) == 1
    assert len(stages) == (2 if mode == "quick" else 6)  # 호출 수는 그대로다


@both
def test_limitation_sentence_is_not_its_own_basis(mode, tmp_path):
    report, _ = review(mode, tmp_path, [], [], [solvable(LIMIT_2, "now", basis=[{"page": 4, "quote": LIMIT_2}])])
    assert report["solvable_limitations"][0]["basis"] == [] and report["solvable_limitations"][0]["conditional"]


@both
def test_nothing_solvable_is_said_plainly_and_the_list_is_capped(mode, tmp_path):
    report, _ = review(mode, tmp_path / "a", [], [], [solvable(LIMIT_3, "new_study")])
    assert report["solvable_limitations"] == []
    text = " ".join(b[1] for b in blocks(report))
    assert "지금 해결할 수 있다고 판단한 한계가 없습니다" in text and LIMIT_3 not in text


def test_at_most_four(tmp_path):
    many = [f"We did not examine whether factor number {w} changed the association." for w in ("one", "two", "three", "four", "five", "six")]
    pages = PAGES | {4: "Limitations\n" + " ".join(many)}
    fake = FakeBackend({"single": {"summary": "S", "findings": []},
                        "verify": {"verdicts": [], "limitations": [solvable(q, "now") for q in many + many]}})
    assert len(run_quick(from_pages(pages), tmp_path / "r", fake)["solvable_limitations"]) == 4


def test_every_output_format_shows_the_section(tmp_path):
    report, _ = review("quick", tmp_path, [], [], [
        solvable(LIMIT_2, "now", data_confirmed=False), solvable(LIMIT, "small_data", basis=[], data_confirmed=False)])
    docx = "\n".join(p.text for p in Document(io.BytesIO(to_docx(build_share(report, day=DAY)))).paragraphs)
    for text in (docx, to_html(report)):
        for expected in ("지금 해결할 수 있는 한계", LIMIT_2, DATA, "나이 상호작용 항", "작업량 작음", "이 자료가 있다면", "구할 수 있다면", "[  ]"):
            assert expected in text
        section = text[text.index("지금 해결할 수 있는 한계"):text.index("확인하지 못한 것")]
        assert "[중대]" not in section and "[보통]" not in section
    script = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "solvable_limitations" in script and "이 자료가 있다면" in script and "contradicts_limitation" in script


def test_old_reports_without_the_section_do_not_claim_there_are_none():
    assert not any("지금 해결할 수" in b[1] for b in blocks({"findings": []}))


@both
def test_verifier_sees_what_other_findings_propose(mode, tmp_path):
    proposal = "지역별 시청 기록을 공개 자료에서 받아 비교한다"
    found = finding(RATE, 2, "모집 경로의 편향")
    found["fix"] = {"action": proposal}
    seen = []

    def verify(task):
        seen.append(task)
        return {"verdicts": [{"id": "A1" if mode == "quick" else "M1", "status": "supported", "reason": "r"}]}

    fake = FakeBackend({"single": {"summary": "S", "findings": [found]}, "analyze": {"title": "T"},
                        "review_theory": {"findings": []}, "review_methods": {"findings": [found]},
                        "review_media": {"findings": []}, "verify": verify, "edit": {"overall": "o", "items": []}})
    (run_quick if mode == "quick" else run_review)(from_pages(PAGES), tmp_path / "r", fake)
    assert proposal in seen[0]


@both
def test_partial_improvement_is_labelled_with_what_remains(mode, tmp_path):
    remaining = "대학생이 아닌 성인의 반응은 여전히 알 수 없다"
    report, _ = review(mode, tmp_path, [], [], [solvable(LIMIT, "small_data", partial=True, remaining=remaining,
                                                        external_data="국가 단위 이용 통계")])
    item = report["solvable_limitations"][0]
    assert item["partial"] and item["remaining"] == remaining and item["conditional"]
    for text in (" ".join(b[1] for b in blocks(report)),
                 "\n".join(p.text for p in Document(io.BytesIO(to_docx(build_share(report, day=DAY)))).paragraphs)):
        assert "일부 보완" in text and remaining in text and "국가 단위 이용 통계" in text
        assert "구할 수 있다면" in text and "이 자료가 있다면" not in text
    script = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "일부 보완" in script and "구할 수 있다면" in script and "x.remaining" in script


@both
def test_small_data_is_always_conditional_even_with_a_basis(mode, tmp_path):
    report, _ = review(mode, tmp_path, [], [], [solvable(LIMIT, "small_data", data_confirmed=True)])
    assert report["solvable_limitations"][0]["conditional"]
    report, _ = review(mode, tmp_path / "now", [], [], [solvable(LIMIT_2, "now", data_confirmed=True)])
    assert not report["solvable_limitations"][0]["conditional"]


@both
def test_new_study_reason_is_saved_but_not_listed(mode, tmp_path):
    reason = "새 참가자를 모아 여러 시점에 다시 재야 한다."
    report, _ = review(mode, tmp_path, [], [], [solvable(LIMIT_3, "new_study", reason=reason)])
    saved = (tmp_path / "run" / "limitations_review.json").read_text(encoding="utf-8")
    assert reason in saved and report["solvable_limitations"] == [] and reason not in str(report)


def test_verify_prompt_gives_the_order_of_judgement():
    text = load_prompt("verify")
    assert "애매하면 new_study" not in text and "억지로" in text
    order = [text.index(x) for x in ("① 원고에 이미 있는 자료", "② 공개 통계나 작은 추가 자료", "③ 둘 다 아니면")]
    assert order == sorted(order)
    for key in ("fix_proposal", '"partial"', '"remaining"', '"external_data"', '"reason"', "구할 수 있다면"):
        assert key in text
