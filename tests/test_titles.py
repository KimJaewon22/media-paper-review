"""지적마다 40자 안팎의 제목을 두고, 긴 문장은 본문으로 내린다."""
import io
from datetime import date

from docx import Document
from test_api import STATIC, client_for, make_pdf, upload
from test_graph import PAGES, answers
from test_quick import PAGES as QUICK_PAGES
from test_quick import quick_answers

from paper_agent.graph.build import run_review
from paper_agent.graph.quick import run_quick
from paper_agent.ingest.build import from_pages
from paper_agent.llm.context import load_prompt
from paper_agent.llm.fake import FakeBackend
from paper_agent.report.docx_export import to_docx
from paper_agent.report.render import blocks, short_title, to_html
from paper_agent.report.share import build as build_share

LONG = "표본 산출 과정이 보고되지 않아 312명이 어떤 모집단에서 어떻게 뽑혔는지 알 수 없고, 응답률과 제외 기준도 확인할 수 없다. 둘째 문장이다."

DAY = date(2026, 12, 24)


def test_short_title_falls_back_to_the_first_clause():
    assert short_title({"title": "표본 산출 과정이 없음", "claim": LONG}) == "표본 산출 과정이 없음"
    for title in ("", "가" * 80):
        made = short_title({"title": title, "claim": LONG})
        assert 10 <= len(made) <= 45 and made.rstrip("…") and LONG.startswith(made.rstrip("…"))
    assert short_title({"claim": "짧은 주장이다."}) == "짧은 주장이다"


def test_precise_review_takes_titles_from_the_editor(tmp_path):
    a = answers()
    a["edit"]["items"][0]["title"] = "인과를 단정하는 결론"
    report = run_review(from_pages(PAGES), tmp_path / "r", FakeBackend(a))
    assert report["findings"][0]["title"] == "인과를 단정하는 결론" and report["findings"][0]["claim"] == "단정 표현"
    assert report["findings"][1]["title"] == "이론"  # 제목이 없으면 본문에서 만든다


def test_quick_review_narrows_the_title_with_the_claim(tmp_path):
    a = quick_answers()
    a["single"]["findings"][0]["title"] = "작은 제목"
    a["single"]["findings"][1]["title"] = "지나치게 센 제목"
    report = run_quick(from_pages(QUICK_PAGES), tmp_path / "r", FakeBackend(a))
    assert {f["claim"]: f["title"] for f in report["findings"]} == {"작은 문제": "작은 제목", "좁힌 단정": "좁힌 단정"}
    a["verify"]["verdicts"][1]["corrected_title"] = "좁힌 제목"
    report = run_quick(from_pages(QUICK_PAGES), tmp_path / "r2", FakeBackend(a))
    assert {f["title"] for f in report["findings"]} == {"작은 제목", "좁힌 제목"}


def test_reports_show_the_title_as_heading_and_the_claim_as_body():
    report = {"title": "T", "findings": [{"id": "F1", "severity": "major", "title": "짧은 제목", "claim": LONG, "evidence": [], "fix": {}}]}
    rows = [b[:2] for b in blocks(report)]
    assert ("h3", "F1 [중대] 짧은 제목") in rows and ("p", LONG) in rows
    assert rows.index(("p", LONG)) == rows.index(("h3", "F1 [중대] 짧은 제목")) + 1
    assert "<h3>F1 [중대] 짧은 제목</h3>" in to_html(report)
    assert LONG in [p.text for p in Document(io.BytesIO(to_docx(build_share(report, day=DAY)))).paragraphs]


def test_a_claim_that_is_its_own_title_is_not_repeated():
    report = {"findings": [{"id": "F1", "severity": "minor", "claim": "짧은 주장이다.", "evidence": [], "fix": {}}]}
    assert sum("짧은 주장이다" in b[1] for b in blocks(report)) == 1


def test_old_reports_get_titles_in_the_api(tmp_path):
    from test_api import answers as api_answers
    client, jobs = client_for(tmp_path, FakeBackend(api_answers()))
    job_id = upload(client, make_pdf(tmp_path / "a.pdf")).json()["id"]
    jobs.wait_idle()
    path = jobs.path(job_id) / "report.json"
    path.write_text(path.read_text(encoding="utf-8").replace('"title": "표본 산출 과정이 없다"', '"title": ""'), encoding="utf-8")
    assert client.get(f"/api/jobs/{job_id}/report").json()["report"]["findings"][0]["title"] == "표본 산출 과정이 없다"
    assert "f.title" in (STATIC / "app.js").read_text(encoding="utf-8")


def test_prompts_ask_for_titles():
    assert '"title"' in load_prompt("edit") and "40자" in load_prompt("edit")
    assert "findings의 각 항목" in load_prompt("quick_extra") and "corrected_title" in load_prompt("verify")
    assert "40자" not in load_prompt("single")  # 비교군 A의 프롬프트는 그대로 둔다
