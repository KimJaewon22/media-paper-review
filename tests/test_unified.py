"""통합 검토: 갈림길, 전문가, 검증, 병합, 재개, 호출 상한. LLM을 부르지 않는다."""
import json
import sqlite3

import pytest
from test_figure_stage import LINE, READ
from test_figure_stage import make_pdf as make_figure_pdf

from evals.pinned import STAGES as PINNED
from paper_agent import settings
from paper_agent.graph.calls import UnifiedCalls
from paper_agent.graph.routing import CLOSE_SCORE, methods_reasons, theory_reasons
from paper_agent.graph.unified import (
    UnifiedReviewer,
    duplicate_groups,
    normal_practices,
    run_unified,
    with_rules,
)
from paper_agent.ingest.build import from_pages, from_pdf
from paper_agent.llm.base import LLMError, UsageLimitError
from paper_agent.llm.fake import FakeBackend

SECRET = "The confidential manuscript sentence about news trust among adults."
OVER = "This shows that news use shapes trust among all people everywhere."
PAGES = {1: f"Introduction\n{SECRET} RQ1: Does news use relate to trust in the long run?",
         2: "Method\nWe estimated a mediation model on the 412 survey answers in the sample.",
         3: f"Results\nThe mediation effect was b = .21 in the full model.\nDiscussion\n{OVER}",
         4: "Limitations\nA limitation is that we measured news use only once in a single week."}


def f(page, quote, claim, **kw):
    return {"category": "design", "severity": "minor", "title": claim, "claim": claim, "evidence": [{"page": page, "quote": quote}],
            "fix": {"action": "고친다"}} | kw


def base(**over):
    return {"title": "T", "summary": "S", "design_types": ["survey", "bogus"], "strengths": ["강점"],
            "research_questions": [{"id": "RQ1", "page": 1, "text": "Does news use relate to trust in the long run?", "answered_page": 3}],
            "core_claims": [{"id": "K1", "page": 3, "claim": "c"}], "risk_zones": [],
            "findings": [f(1, SECRET, "첫 문제"), f(3, OVER, "둘째 문제"), f(1, "not in the paper at all", "허위")],
            "reviewer_questions": [{"question": "왜?"}], "not_checked": ["부록 파일"]} | over


HARD = [{"area": "methods", "pages": [3], "why": "매개", "difficulty": "hard"}]
OPEN = [{"id": "RQ1", "page": 1, "text": "Does news use relate to trust in the long run?", "answered_page": None}]


def verdict(i, status="supported", severity="minor", **kw):
    return {"id": i, "answer_page": None, "answer_quote": "", "reason": f"{i} 확인", "status": status, "severity": severity} | kw


def verify(*rows, overall=(), limitations=()):
    return {"verdicts": list(rows), "limitations": list(limitations), "overall": list(overall)}


def answers(**over):
    return {"base": base(), "verify": verify(verdict("B1"), verdict("B2", severity="major"), verdict("M1"), verdict("T1"))} | over


METHODS = {"findings": [f(2, "We estimated a mediation model on the 412 survey answers", "방법 문제")]}
THEORY = {"findings": [f(1, "Does news use relate to trust", "이론 문제")]}


def run(tmp_path, backend, **kw):
    return run_unified(from_pages(PAGES), tmp_path / "run", backend, **kw)


def stages(backend):
    return [c["stage"] for c in backend.calls]


def test_usual_review_is_two_calls(tmp_path):
    seen, fake = [], FakeBackend(answers(verify=verify(verdict("B1"), verdict("B2", severity="major"), overall=[
        {"text": "둘째가 가장 위험합니다.", "finding_ids": ["B2"]}, {"text": "근거 없는 문장.", "finding_ids": []}])))
    report = run(tmp_path, fake, progress=seen.append)
    assert stages(fake) == ["base", "verify"] and [c["effort"] for c in fake.calls] == ["high", "medium"]
    assert seen == ["retrieve", "base", "route", "verify", "finalize"]
    assert report["mode"] == "unified" and report["routing"] == [] and report["llm_calls"] == 2 and report["repair_calls"] == 0
    assert [(x["id"], x["claim"], x["severity"]) for x in report["findings"]] == [("F1", "둘째 문제", "major"), ("F2", "첫 문제", "minor")]
    assert report["overall"] == "둘째가 가장 위험합니다." and report["design_types"] == ["survey"]
    assert [r["reason"] for r in report["removed"]] == ["인용문을 원고에서 찾지 못함"]
    assert "부록 파일" in report["not_checked"] and report["reviewer_questions"][0]["question"] == "왜?"
    assert run(tmp_path, FakeBackend({})) == report


def test_one_expert_gets_the_base_findings_and_may_find_nothing(tmp_path):
    fake = FakeBackend(answers(base=base(risk_zones=HARD), expert_methods={"findings": []}))
    report = run(tmp_path, fake)
    assert stages(fake) == ["base", "expert_methods", "verify"] and len(report["findings"]) == 2
    assert [r["expert"] for r in report["routing"]] == ["methods"] and "2, 3쪽" in report["routing"][0]["reasons"][0]
    task = fake.calls[1]["task"]
    assert '"claim": "첫 문제"' in task and "빈 목록은 정상적인 답이다" in task and fake.calls[1]["effort"] == "high"
    assert not any("실패" in x for x in report["not_checked"])


def test_parallel_experts_do_not_trip_over_the_counter(tmp_path):
    """Windows에서 한 전문가가 횟수 파일을 읽는 동안 다른 전문가가 그 파일을 바꾸면 실패하던 문제."""
    ready = answers(base=base(risk_zones=HARD, research_questions=OPEN), expert_methods=METHODS, expert_theory=THEORY)
    for i in range(15):
        assert run(tmp_path / str(i), FakeBackend(ready))["llm_calls"] == 4


def test_two_experts_methods_first(tmp_path):
    fake = FakeBackend(answers(base=base(risk_zones=HARD, research_questions=OPEN), expert_methods=METHODS, expert_theory=THEORY))
    report = run(tmp_path, fake)
    assert sorted(stages(fake)[1:3]) == ["expert_methods", "expert_theory"] and stages(fake)[3:] == ["verify"]
    assert [r["expert"] for r in report["routing"]] == ["methods", "theory"] and "RQ1" in report["routing"][1]["reasons"][0]
    assert {"방법 문제", "이론 문제"} <= {x["claim"] for x in report["findings"]} and report["llm_calls"] == 4


@pytest.mark.parametrize("kw, called", [({"experts": ()}, []), ({"experts": ("theory",)}, ["expert_theory"]),
                                        ({"max_experts": 1}, ["expert_methods"])])
def test_experts_can_be_restricted(tmp_path, kw, called):
    fake = FakeBackend(answers(base=base(risk_zones=HARD, research_questions=OPEN), expert_methods=METHODS, expert_theory=THEORY))
    run(tmp_path, fake, **kw)
    assert stages(fake) == ["base", *called, "verify"]
    skipped = json.loads((tmp_path / "run" / "routing.json").read_text(encoding="utf-8"))["skipped"]
    assert len(skipped) == 2 - len(called) and all(r["reasons"] for r in skipped)


@pytest.mark.parametrize("answer", [LLMError("boom", "timeout"), RuntimeError("x"), "not json"])
def test_failed_expert_still_gives_a_report(tmp_path, answer):
    fake = FakeBackend(answers(base=base(risk_zones=HARD, research_questions=OPEN), expert_methods=answer, expert_theory=THEORY,
                               repair="still bad"))
    report = run(tmp_path, fake)
    assert {"첫 문제", "이론 문제"} <= {x["claim"] for x in report["findings"]}
    assert any("방법·통계 전문가" in x and "실패" in x for x in report["not_checked"])


@pytest.mark.parametrize("stopped, left", [
    ("base", ["base", "expert_methods", "expert_theory", "verify"]), ("expert_methods", ["expert_methods", "verify"]),
    ("verify", ["verify"])])
def test_usage_limit_stops_and_resumes(tmp_path, stopped, left):
    ready = answers(base=base(risk_zones=HARD, research_questions=OPEN), expert_methods=METHODS, expert_theory=THEORY)
    with pytest.raises(UsageLimitError):
        run(tmp_path, FakeBackend(ready | {stopped: UsageLimitError("한도")}))
    again = FakeBackend(ready)
    report = run(tmp_path, again)
    assert sorted(stages(again)) == sorted(left) and report["llm_calls"] == 4 and len(report["findings"]) == 4


def test_limit_during_repair_keeps_the_paid_answer(tmp_path):
    with pytest.raises(UsageLimitError):
        run(tmp_path, FakeBackend(answers(base="{bad json}", repair=UsageLimitError("한도"))))
    again = FakeBackend(answers(repair=base()))
    report = run(tmp_path, again)
    assert stages(again) == ["repair", "verify"] and report["llm_calls"] == 3 and report["repair_calls"] == 1


def test_experts_cannot_use_up_the_verify_slot(tmp_path):
    ready = answers(base=[base(risk_zones=HARD, research_questions=OPEN)], expert_methods="bad", expert_theory="bad",
                    repair=["bad", verify(verdict("B1"), verdict("B2"))], verify="bad")
    fake = FakeBackend(ready)
    report = run(tmp_path, fake)
    assert stages(fake).count("repair") == 2 and stages(fake)[-2:] == ["verify", "repair"]  # 수리 하나는 검증의 몫이다
    assert len(report["findings"]) == 2 and len(fake.calls) <= settings.UNIFIED_CALLS_PER_PAPER - 1


def test_budget_reserves_one_call_for_verify(tmp_path):
    class Context:
        hash = "h"
    calls = UnifiedCalls(None, Context(), tmp_path, "r", cap=settings.UNIFIED_CALLS_PER_PAPER, last_stage="verify", mode="unified")
    for stage in ("figures", "base", "expert_methods", "expert_theory"):
        calls._spend(stage)
    with pytest.raises(LLMError):
        calls._spend("base")
    calls._spend("repair")
    with pytest.raises(LLMError):
        calls._spend("repair")
    calls._spend("verify")
    assert calls._may_repair("verify")
    calls._spend("repair")
    assert (calls.used, calls.repairs) == (7, 2)


# 검증과 병합 -----------------------------------------------------------
def test_partial_keeps_the_verifiers_severity_and_false_rebuttal_is_verify(tmp_path):
    rows = verify(verdict("B1", "partial", "major", corrected_claim="좁힌 주장"),
                  verdict("B2", "refuted", "minor", answer_page=1, answer_quote="an answer that does not exist"))
    report = run(tmp_path, FakeBackend(answers(verify=rows)))
    assert [(x["claim"], x["severity"]) for x in report["findings"]] == [("좁힌 주장", "major"), ("둘째 문제", "verify")]


@pytest.mark.parametrize("links, groups", [
    ({"a": "b", "b": "c"}, [["c", "a", "b"], ["d"]]),              # 사슬
    ({"a": "b", "b": "a"}, [["a", "b"], ["c"], ["d"]]),            # 서로 가리키는 고리
    ({"a": "b", "b": "c", "c": "b"}, [["b", "a", "c"], ["d"]]),    # 고리로 들어가는 사슬
    ({"a": "a", "b": "zzz", "c": "removed"}, [["a"], ["b"], ["c"], ["d"]]),
])
def test_duplicate_groups(links, groups):
    assert duplicate_groups(["a", "b", "c", "d"], links) == groups


def test_duplicates_are_merged_with_all_evidence(tmp_path):
    extra = [f(2, "We estimated a mediation model on the 412", "잘린 지적"), f(1, "Does news use relate to trust", "뺄 지적")]
    rows = verify(verdict("B1", severity="major", duplicate_of="B2", priority=2), verdict("B2", priority=5), verdict("B3", priority=1),
                  verdict("B4", "refuted"), overall=[{"text": "하나.", "finding_ids": ["B1"]}, {"text": "둘.", "finding_ids": ["B3", "B4"]}])
    report = run(tmp_path, FakeBackend(answers(
        base=base(findings=[f(1, SECRET, "첫 문제"), f(3, OVER, "둘째 문제"), *extra]), verify=rows)))
    first, second = report["findings"]
    assert first["claim"] == "둘째 문제" and first["severity"] == "major" and {e["page"] for e in first["evidence"]} == {1, 3}
    assert second["claim"] == "잘린 지적" and report["overall"] == "하나."


def test_duplicate_of_a_removed_finding_survives(tmp_path):
    report = run(tmp_path, FakeBackend(answers(verify=verify(verdict("B1", duplicate_of="B2"), verdict("B2", "refuted")))))
    assert [x["claim"] for x in report["findings"]] == ["첫 문제"]


def test_overall_falls_back_when_no_sentence_or_finding_survives(tmp_path):
    gone = [{"text": "뺀 지적 이야기.", "finding_ids": ["B2"]}]
    one = run(tmp_path, FakeBackend(answers(verify=verify(verdict("B1"), verdict("B2", "refuted"), overall=gone))))
    assert "1개입니다" in one["overall"] and "첫 문제" in one["overall"] and "뺀 지적" not in one["overall"]
    none = run(tmp_path / "b", FakeBackend(answers(verify=verify(verdict("B1", "refuted"), verdict("B2", "refuted"), overall=gone))))
    assert none["overall"] == "검증을 통과한 지적이 없습니다." and none["findings"] == []


def test_solvable_limitations_come_from_the_same_verify_call(tmp_path):
    row = {"id": "L1", "quote": "A limitation is that we measured news use only once in a single week.", "kind": "now",
           "method": "재분석한다", "basis": [{"page": 2, "quote": "We estimated a mediation model on the 412"}], "data_confirmed": True}
    report = run(tmp_path, FakeBackend(answers(verify=verify(verdict("B1"), verdict("B2"), limitations=[row]))))
    assert report["solvable_limitations"][0]["kind"] == "now"


# 그림 -----------------------------------------------------------------
def figure_run(tmp_path, figures, count=1, rows=(), verdicts=()):
    pdf = make_figure_pdf(tmp_path / "a.pdf", count)
    fake = FakeBackend({"figures": figures, "base": base(findings=list(rows)), "verify": verify(*verdicts)})
    return run_unified(from_pdf(pdf), tmp_path / "r", fake, pdf=pdf), fake


def test_figures_are_read_only_when_there_are_figures(tmp_path):
    report, fake = figure_run(tmp_path, READ, rows=[f(1, LINE, "문제")], verdicts=[verdict("B1")])
    assert stages(fake) == ["figures", "base", "verify"] and report["llm_calls"] == 3
    assert all("figures.readings" in c["task"] for c in fake.calls[1:])
    (tmp_path / "n").mkdir()
    report, fake = figure_run(tmp_path / "n", READ, 0, [f(1, LINE, "문제")], [verdict("B1")])
    assert stages(fake) == ["base", "verify"] and "figures.readings" not in fake.calls[0]["task"]


def test_confirmed_figure_mismatch_becomes_a_candidate(tmp_path):
    read = json.loads(json.dumps(READ))
    read["figures"][0]["inconsistencies"] = [{"figure_value": "57%", "precision": "exact", "against": "text", "page": 1,
                                              "quote": LINE, "explanation": "본문은 75%인데 그림은 57%이다."}]
    report, fake = figure_run(tmp_path, read, verdicts=[verdict("G1", severity="major")])
    assert '"id": "G1"' in fake.calls[-1]["task"]
    found = report["findings"][0]
    assert found["severity"] == "major" and found["figure_evidence"][0]["precision"] == "exact" and found["evidence"][0]["page"] == 1
    # 기본 심사도 같은 문제를 적었으면 검증의 표시로 합친다
    (tmp_path / "m").mkdir()
    report, _ = figure_run(tmp_path / "m", read, rows=[f(1, LINE, "비율 문제")], verdicts=[verdict("B1"), verdict("G1", duplicate_of="B1")])
    assert [x["claim"] for x in report["findings"]] == ["비율 문제"] and report["findings"][0]["figure_evidence"]


# 갈림길 ---------------------------------------------------------------
def test_methods_signals():
    m = from_pages(PAGES)
    assert methods_reasons(m, base(), None) == [] and methods_reasons(m, base(risk_zones=HARD), None)
    easy = from_pages({1: "Method\nWe counted posts.", 2: "Results\nA mediation model appears once."})
    assert methods_reasons(easy, base(risk_zones=HARD), None) == []
    open_number = base(findings=[f(3, OVER, "수치", category="statistics", severity="verify")])
    assert "3쪽" in methods_reasons(m, open_number, None)[0]
    assert methods_reasons(m, base(findings=[f(3, OVER, "수치", category="statistics")]), None) == []
    for check, fired in (("rounding_difference", False), ("decision_error", True)):
        m.statistics = [{"check": check, "page": 2}]
        assert bool(methods_reasons(m, base(), None)) is fired


def test_theory_signals():
    m = from_pages(PAGES)
    hit = {"paper_id": "p", "title": "P", "score": CLOSE_SCORE, "already_cited": False}
    lit = lambda **kw: {"claims": {"manuscript": [hit | kw]}}  # noqa: E731
    assert theory_reasons(m, base(), lit()) and not theory_reasons(m, base(), lit(score=CLOSE_SCORE - .01))
    assert not theory_reasons(m, base(), lit(already_cited=True))
    invented = [{"id": "RQ7", "page": 1, "text": "An invented question that is nowhere", "answered_page": None}]
    assert theory_reasons(m, base(research_questions=OPEN), {"claims": {}}) and not theory_reasons(
        m, base(research_questions=invented), {"claims": {}})


# 문헌, 상태, 표, 프롬프트 -----------------------------------------------
class Lit:
    calls = 0

    def for_manuscript(self, m, title=""):
        self.calls += 1
        return {"status": "ok", "scope": "1편", "claims": {"manuscript": [
            {"paper_id": "p1", "title": "P", "score": .6, "already_cited": False}]}}


def test_literature_reaches_the_base_review_and_the_report(tmp_path):
    linked = f(1, SECRET, "문헌 문제", literature=[{"paper_id": "p1"}, {"paper_id": "made-up"}])
    fake = FakeBackend(answers(base=base(findings=[linked]), verify=verify(verdict("B1"))))
    report = run(tmp_path, fake, retriever=Lit())
    assert '"paper_id": "p1"' in fake.calls[0]["task"] and [x["paper_id"] for x in report["literature"]] == ["p1"]
    assert [x["paper_id"] for x in report["findings"][0]["literature"]] == ["p1"]


def test_coder_check_passes_facts_only(tmp_path):
    pages = {1: "Method\nTwo coders independently coded all of the 412 posts in the sample.", 2: "Results\nPosts were positive."}
    fake = FakeBackend({"base": base(findings=[])})
    run_unified(from_pages(pages), tmp_path / "r", fake)
    task = fake.calls[0]["task"]
    block = json.loads(task[task.index("<data>") + 6:task.index("</data>")])["coder_check"]
    assert len(block) == 1 and set(block[0]) == {"id", "check", "page", "quote"}


def test_failed_search_does_not_stop_the_review(tmp_path):
    report = run(tmp_path, FakeBackend(answers()), retriever=object())
    assert report["findings"] and any("문헌 검색을 하지 않아" in x for x in report["not_checked"])


def test_state_has_no_manuscript_text(tmp_path):
    run(tmp_path, FakeBackend(answers(base=base(risk_zones=HARD, research_questions=OPEN), expert_methods=METHODS, expert_theory=THEORY)))
    with sqlite3.connect(tmp_path / "run" / "checkpoint.sqlite") as db:
        dump = "\n".join(str(x) for x in db.iterdump())
    for text in (SECRET, "Does news use relate"):
        assert text not in dump and text.encode().hex().upper() not in dump.upper()


def test_stage_table():
    settings.validate_stages()
    settings.validate_stages(PINNED)  # 예전 평가용 표에는 새 줄이 없어도 된다
    assert settings.stage("unified", "verify") == settings.STAGES["unified.verify"]
    assert settings.required_clis("unified") == ("claude",)
    with pytest.raises(ValueError, match="base"):
        table = dict(settings.STAGES)
        saved, settings.STAGES = settings.STAGES, {k: v for k, v in table.items() if k != "base"}
        try:
            settings.validate_stages()
        finally:
            settings.STAGES = saved


def test_prompts_share_one_severity_rule_and_leave_no_placeholder(tmp_path):
    rule = "고치지 않으면 핵심 결론이 틀리거나 게재를 거절당할 만한 것, 또는 최종 추정치나 초록의 수치가 바뀌는 오류."
    fake = FakeBackend(answers(base=base(risk_zones=HARD), expert_methods=METHODS))
    run(tmp_path, fake)
    assert len(fake.calls) == 3 and all(rule in c["task"] and "{{" not in c["task"] for c in fake.calls)
    shape = with_rules("unified_verify").rsplit('{"verdicts"', 1)[1]
    assert shape.index("answer_quote") < shape.index('"reason"') < shape.index('"status"') < shape.index('"overall"')
    assert "P-ALL" not in fake.calls[0]["task"] and "초록, 본문, 표의 수치가 서로 다른 것" not in json.dumps(normal_practices(["survey"]), ensure_ascii=False)


def test_graph_nodes(tmp_path):
    from paper_agent.graph.unified import build_unified
    nodes = build_unified(UnifiedReviewer(from_pages(PAGES), tmp_path, None)).get_graph().nodes
    assert {"figures", "retrieve", "base", "route", "expert_methods", "expert_theory", "gather", "verify", "finalize"} <= set(nodes)
