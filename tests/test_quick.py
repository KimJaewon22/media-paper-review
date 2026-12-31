"""빠른 검토: 단일 호출 + 검증. 정밀 검토와 같은 보고서 형식을 낸다."""
import json

from test_api import HEAD, QUOTE, answers, client_for, make_pdf, upload

from paper_agent.graph.quick import run_quick
from paper_agent.ingest.build import from_pages
from paper_agent.llm.fake import FakeBackend

PAGES = {1: f"Introduction\n{QUOTE} RQ1: Does use relate to trust?",
         2: "Method\nTwo coders independently coded all of the 412 posts in the sample.",
         3: "Discussion\nThis proves that news use causes trust among all people everywhere."}


def found(page, quote, claim, **kw):
    return {"category": "design", "severity": "minor", "claim": claim, "evidence": [{"page": page, "quote": quote}],
            "fix": {"action": "고친다"}} | kw


def quick_answers(**over):
    return {"single": {"title": "T", "summary": "총평", "strengths": ["강점"], "design_types": ["survey", "bogus"], "findings": [
                found(1, QUOTE, "작은 문제"), found(3, "This proves that news use causes trust", "단정", severity="major",
                                                fix={"action": "낮춘다", "example_text": "In our 999 cases it was related."}),
                found(2, "Two coders independently coded all", "이미 답이 있음"), found(1, "not in the paper at all", "허위")],
                "reviewer_questions": [{"question": "왜?"}], "not_checked": ["부록 파일"]},
            "verify": {"verdicts": [
                {"id": "A1", "status": "supported", "severity": "minor", "reason": "맞음"},
                {"id": "A2", "status": "partial", "severity": "minor", "corrected_claim": "좁힌 단정", "reason": "일부"},
                {"id": "A3", "status": "refuted", "answer_page": 1, "answer_quote": QUOTE, "reason": "1쪽에 있음"}]}} | over


def test_quick_review_uses_two_calls_and_the_same_report_format(tmp_path):
    fake = FakeBackend(quick_answers())
    report = run_quick(from_pages(PAGES), tmp_path / "run", fake)
    assert [c["stage"] for c in fake.calls] == ["single", "verify"] and report["llm_calls"] == 2
    assert {f["claim"] for f in report["findings"]} == {"작은 문제", "좁힌 단정"} and report["design_types"] == ["survey"]
    fixes = {f["claim"]: f["fix"] for f in report["findings"]}
    assert fixes["좁힌 단정"]["example_text"] == "In our [  ] cases it was related." and "999" in fixes["좁힌 단정"]["example_note"]
    reasons = " ".join(r["reason"] for r in report["removed"])
    assert "1쪽에 있음" in reasons and "인용문을 원고에서 찾지 못함" in reasons and "999" not in reasons
    assert report["mode"] == "quick" and any("심사에는 문헌을 쓰지 않아" in x for x in report["not_checked"]) and "부록 파일" in report["not_checked"]
    assert run_quick(from_pages(PAGES), tmp_path / "run", fake) == report and len(fake.calls) == 2


def test_major_findings_come_first(tmp_path):
    verdicts = quick_answers()["verify"]["verdicts"]
    verdicts[1] = {"id": "A2", "status": "supported", "severity": "major", "reason": "맞음"}
    report = run_quick(from_pages(PAGES), tmp_path / "run", FakeBackend(quick_answers(verify={"verdicts": verdicts})))
    assert [f["severity"] for f in report["findings"]] == ["major", "minor"] and report["findings"][0]["id"] == "F1"


def test_old_modes_are_still_accepted_by_the_api(tmp_path):
    backend = FakeBackend(answers() | {"single": quick_answers()["single"]}
                          | {"verify": lambda task: {"verdicts": [{"id": i, "status": "supported", "reason": "r"} for i in ("A1", "M1")]}})
    client, jobs = client_for(tmp_path, backend)
    pdf = make_pdf(tmp_path / "a.pdf")
    head = {**HEAD, "X-Filename": "a.pdf"}
    job = client.post("/api/jobs?consent=true&mode=quick", content=pdf, headers=head).json()
    assert job["mode"] == "quick" and list(job["stages"]) == ["ingest", "figures", "single", "verify", "finalize"]
    jobs.wait_idle()
    done = client.get(f"/api/jobs/{job['id']}").json()
    assert done["status"] == "done"
    assert {k for k, v in done["stages"].items() if v != "done"} == {"figures"} and done["stages"]["figures"] == "skipped"
    assert [c["stage"] for c in backend.calls] == ["single", "verify"]
    precise = upload(client, pdf).json()
    jobs.wait_idle()
    assert precise["mode"] == "precise" and "review_media" in precise["stages"] and "single" not in precise["stages"]
    assert client.get(f"/api/jobs/{precise['id']}/report").json()["report"]["mode"] == "precise"
    assert client.post("/api/jobs?consent=true&mode=best", content=pdf, headers=head).status_code == 422


def test_old_jobs_without_a_mode_resume_as_precise(tmp_path):
    client, jobs = client_for(tmp_path, FakeBackend(answers()))
    job_id, folder = jobs.new_folder()
    make_pdf(folder / "paper.pdf")
    (folder / "job.json").write_text(json.dumps({"id": job_id, "filename": "a", "created": 1, "status": "limit", "error": "",
                                                 "stages": {"ingest": "done", "analyze": "failed"}, "resumable": True}), encoding="utf-8")
    client.post(f"/api/jobs/{job_id}/resume", headers=HEAD)
    jobs.wait_idle()
    assert client.get(f"/api/jobs/{job_id}/report").json()["report"]["mode"] == "precise"
