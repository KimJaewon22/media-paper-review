"""그림 읽기 단계가 검토 흐름에 들어간 모습. 가짜 백엔드만 쓴다."""
import json

import pytest
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from paper_agent.graph import figure_stage
from paper_agent.graph.build import run_review
from paper_agent.graph.quick import run_quick
from paper_agent.ingest.build import from_pdf
from paper_agent.llm.base import LLMError, UsageLimitError
from paper_agent.llm.fake import FakeBackend
from paper_agent.report.render import to_markdown
from paper_agent.schema import Finding

LINE = "In the video warning condition, 75% of participants refrained from sharing the post."


def make_pdf(path, figures=1):
    c = canvas.Canvas(str(path), pagesize=A4)
    for i in range(12):
        c.drawString(60, 780 - i * 16, LINE if i == 0 else f"Filler sentence number {i} about the survey method.")
    c.showPage()
    for n in range(1, figures + 1):
        c.line(90, 420, 490, 420)
        for i, value in enumerate((34, 48, 57)):
            c.rect(130 + i * 120, 420, 70, value * 4, fill=1)
        c.drawString(90, 380, f"Figure {n}. Refraining from sharing, by condition.")
        for i in range(6):  # 글자가 거의 없는 쪽이 많으면 스캔본으로 본다
            c.drawString(90, 340 - i * 16, f"Note {i} on how the shares in this chart were computed for figure {n}.")
        c.showPage()
    c.save()
    return path


READ = {"figures": [{"figure": "1", "page": 2, "type": "막대그래프", "values": [
    {"label": "Video warning", "value": "57%", "precision": "exact"}], "unreadable": ["범례"]}]}


def found(evidence, figure_evidence, **over):
    return {"severity": "major", "category": "results_consistency", "claim": "본문과 그림의 비율이 다르다.",
            "why_it_matters": "결과가 달라진다.", "evidence": evidence, "figure_evidence": figure_evidence,
            "fix": {"action": "맞춘다.", "example_text": "57%"}} | over


def answers(finding, figures=READ):
    return {"figures": figures,
            "single": {"summary": "요약", "findings": [finding]},
            "verify": {"verdicts": [{"id": "A1", "status": "supported", "severity": "major"}]}}


def quick(tmp_path, finding, figures=READ, count=1):
    pdf = make_pdf(tmp_path / "a.pdf", count)
    backend = FakeBackend(answers(finding, figures))
    return run_quick(from_pdf(pdf), tmp_path / "r", backend, pdf=pdf), backend


QUOTE = [{"page": 1, "quote": LINE}]
SHOWN = [{"figure": "Figure 1", "page": 2, "reading": "Video warning 57%", "precision": "exact"}]


def test_figures_are_read_before_review_and_passed_on(tmp_path):
    report, backend = quick(tmp_path, found(QUOTE, SHOWN))
    assert [c["stage"] for c in backend.calls] == ["figures", "single", "verify"] and backend.calls[0]["images"] == [2]
    assert all("figures.readings" in c["task"] and "57%" in c["task"] for c in backend.calls[1:])
    finding = report["findings"][0]
    assert finding["severity"] == "major" and finding["figure_evidence"][0]["precision"] == "exact"
    assert finding["fix"]["example_text"] == "57%"  # 그림에 적힌 값은 비우지 않는다
    text = " ".join(report["not_checked"])
    assert "2쪽의 그림을 이미지로 읽었습니다" in text and "읽지 못한 부분: 범례" in text and "보지 않았습니다." not in text
    assert "2쪽 그림 1에서 읽음" in to_markdown(report) and report["llm_calls"] == 3


@pytest.mark.parametrize("evidence, figure_evidence, severity", [
    ([], SHOWN, "verify"),                                                            # 그림만 근거
    ([{"page": 1, "quote": "This sentence is nowhere in the manuscript."}], SHOWN, "verify"),
    (QUOTE, [{"figure": "1", "page": 2, "reading": "Video warning 약 55%", "precision": "exact"}], "verify"),  # 눈대중
    (QUOTE, SHOWN, "major"),
])
def test_severity_of_figure_grounded_findings(tmp_path, evidence, figure_evidence, severity):
    report, _ = quick(tmp_path, found(evidence, figure_evidence))
    assert [f["severity"] for f in report["findings"]] == [severity]


@pytest.mark.parametrize("claim, severity", [("본문과 그림의 비율이 다르다.", "verify"), ("축 이름이 없다.", "major")])
def test_guessed_mismatch_is_capped_whatever_the_category(claim, severity):
    finding = Finding.model_validate(found(QUOTE, [{"figure": "1", "page": 2, "reading": "약 55%"}],
                                           category="reporting", claim=claim))
    assert figure_stage.cap_severity(finding) == severity


@pytest.mark.parametrize("reading, precision", [
    ("그림 1의 Video warning 57%", "exact"),
    ("2쪽 그림은 57%인데 본문은 75%", "exact"),   # 75는 확인된 인용문의 수치
    ("Video warning 약 55%", "estimated"),
    ("본문은 75%", "estimated"),                  # 그림의 값이 하나도 없다
])
def test_precision_comes_from_the_reading(reading, precision):
    finding = Finding.model_validate(found(QUOTE, [{"figure": "1", "page": 2, "reading": reading}]))
    assert figure_stage.grounded(finding, {"checked": {"figures": READ["figures"]}})[0].precision == precision


def test_figure_evidence_must_point_at_a_figure_that_was_read(tmp_path):
    report, _ = quick(tmp_path, found([], [{"figure": "7", "page": 9, "reading": "57%"}]))
    assert report["findings"] == [] and report["removed"][0]["id"] == "A1"
    saved = {"checked": {"figures": READ["figures"]}}
    finding = Finding.model_validate(found([], [{"figure": "", "page": "2", "reading": "올라간다"}, "x", None]))
    assert [(e.figure, e.precision) for e in figure_stage.grounded(finding, saved)] == [("1", "estimated")]


def test_no_figures_means_no_call_and_unchanged_tasks(tmp_path):
    pdf = make_pdf(tmp_path / "a.pdf", 0)
    finding = found(QUOTE, [])
    with_pdf, plain = FakeBackend(answers(finding)), FakeBackend(answers(finding))
    report = run_quick(from_pdf(pdf), tmp_path / "a", with_pdf, pdf=pdf)
    run_quick(from_pdf(pdf), tmp_path / "b", plain)
    assert with_pdf.calls == plain.calls and report["llm_calls"] == 2
    assert any("이미지로 볼 그림을 찾지 못했습니다" in t for t in report["not_checked"])


def test_more_than_six_figure_pages(tmp_path):
    read = {"figures": [], "pages_without_figure": []}
    report, backend = quick(tmp_path, found(QUOTE, []), read, count=8)
    assert len(backend.calls[0]["images"]) == 6
    text = " ".join(report["not_checked"])
    assert "그림이 많아 8, 9쪽" in text and "2, 3, 4, 5, 6, 7쪽은 이미지를 보냈지만" in text


@pytest.mark.parametrize("answer", [LLMError("boom", "timeout"), "not json"])
def test_failed_figure_reading_keeps_the_review_and_is_not_retried(tmp_path, answer):
    report, backend = quick(tmp_path, found(QUOTE, SHOWN), answer)
    assert [c["stage"] for c in backend.calls] == ["figures", "single", "verify"]  # 수리 호출도 하지 않는다
    assert any("그림 읽기에 실패해 2쪽" in t for t in report["not_checked"])
    assert report["findings"][0]["figure_evidence"] == []


def test_usage_limit_during_figures_resumes(tmp_path):
    pdf = make_pdf(tmp_path / "a.pdf")
    stopped = FakeBackend(answers(found(QUOTE, SHOWN)) | {"figures": UsageLimitError("limit")})
    with pytest.raises(UsageLimitError):
        run_quick(from_pdf(pdf), tmp_path / "r", stopped, pdf=pdf)
    again = FakeBackend(answers(found(QUOTE, SHOWN)))
    run_quick(from_pdf(pdf), tmp_path / "r", again, pdf=pdf)
    assert [c["stage"] for c in again.calls] == ["figures", "single", "verify"]


def test_precise_review_reads_figures_before_the_reviewers(tmp_path):
    pdf = make_pdf(tmp_path / "a.pdf")
    backend = FakeBackend({
        "analyze": {"title": "t", "summary": "s"}, "figures": READ,
        "review_theory": {"findings": []}, "review_media": {"findings": []},
        "review_methods": {"findings": [found(QUOTE, SHOWN)]},
        "verify": {"verdicts": [{"id": "M1", "status": "supported", "severity": "major"}]},
        "edit": {"overall": "o", "items": [{"source_ids": ["M1"], "severity": "major", "claim": "다르다."}]}})
    report = run_review(from_pdf(pdf), tmp_path / "r", backend, pdf=pdf)
    order = [c["stage"] for c in backend.calls]
    assert order[:2] == ["analyze", "figures"] and order[-2:] == ["verify", "edit"]
    assert all("figures.readings" in c["task"] for c in backend.calls if c["stage"].startswith("review_"))
    assert report["findings"][0]["figure_evidence"] and report["llm_calls"] == 7
    assert json.loads((tmp_path / "r" / "figures.json").read_text(encoding="utf-8"))["status"] == "ok"
