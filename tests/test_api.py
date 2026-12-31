"""FakeBackend로 화면 API의 전체 흐름을 본다. LLM과 네트워크를 쓰지 않는다."""
import io
import json

import pytest
from docx import Document
from fastapi.testclient import TestClient
from reportlab.pdfgen import canvas

from paper_agent.api.app import STATIC, create_app, find_highlights
from paper_agent.llm.base import UsageLimitError
from paper_agent.llm.fake import FakeBackend

HEAD = {"X-Paper-Agent": "1"}
QUOTE = "We surveyed 312 adults about their trust in news and platform use."
LINES = ["A Study of News Trust", QUOTE, "H1: Platform use is positively related to trust in news."]
FILLER = "The analysis considered demographic controls and reported descriptive results in detail."


def make_pdf(path, *, crop=None, pages=2):
    c = canvas.Canvas(str(path), pagesize=(600, 800))
    for n in range(pages):
        c.setFont("Helvetica", 10)
        for i, line in enumerate((LINES if n == 0 else []) + [FILLER] * 6):
            c.drawString(60, 700 - i * 16, line)
        if crop:
            c.setCropBox(crop)
        c.showPage()
    c.save()
    return path.read_bytes()


def answers(**over):
    found = {"severity": "major", "category": "sampling", "claim": "표본 산출 과정이 없다.",
             "why_it_matters": "대표성을 알 수 없다.", "evidence": [{"page": 1, "quote": QUOTE}],
             "fix": {"action": "모집과 제외 과정을 적는다."}}
    base = {
        "analyze": {"title": "News <Trust>", "summary": "요약", "design_types": ["survey"],
                    "core_claims": [{"id": "C1", "page": 1, "claim": "platform use and trust"}]},
        "review_theory": {"findings": []},
        "review_methods": {"findings": [found]},
        "review_media": {"findings": []},
        "verify": {"verdicts": [{"id": "M1", "status": "supported", "severity": "major", "reason": "확인"}]},
        "edit": {"overall": "총평입니다.", "items": [{"source_ids": ["M1"], "priority": 1, "severity": "major",
                                                 "claim": "표본 산출 과정이 없다.", "action": "적는다."}],
                 "reviewer_questions": [{"question": "표본은?", "answer_hint": "절차를 설명"}]},
    }
    return base | over


def client_for(tmp_path, backend, **options):
    app = create_app(tmp_path / "work", lambda: backend, lambda: None, **options)
    return TestClient(app), app.state.jobs


def upload(client, content, *, consent="true", headers=HEAD, name="my%20paper.pdf"):
    return client.post(f"/api/jobs?consent={consent}&mode=precise", content=content, headers={**headers, "X-Filename": name})


def test_full_flow(tmp_path):
    backend = FakeBackend(answers())
    client, jobs = client_for(tmp_path, backend)
    pdf = make_pdf(tmp_path / "a.pdf")
    created = upload(client, pdf)
    assert created.status_code == 201
    job_id = created.json()["id"]
    jobs.wait_idle()
    job = client.get(f"/api/jobs/{job_id}").json()
    assert job["status"] == "done" and job["filename"] == "my paper.pdf"
    assert job["stages"]["recheck"] == "skipped" and job["stages"]["finalize"] == "done"
    assert set(job["stages"].values()) == {"done", "skipped"}
    assert [j["id"] for j in client.get("/api/jobs").json()] == [job_id]

    data = client.get(f"/api/jobs/{job_id}/report").json()
    assert data["must_fix"] == ["F1"] and data["report"]["findings"][0]["claim"] == "표본 산출 과정이 없다."
    assert client.get(f"/api/jobs/{job_id}/pdf").content == pdf
    docx = client.get(f"/api/jobs/{job_id}/docx")
    assert "표본 산출 과정이 없다" in "\n".join(p.text for p in Document(io.BytesIO(docx.content)).paragraphs)
    image = client.get(f"/api/jobs/{job_id}/page/1")
    assert image.headers["content-type"] == "image/png" and image.content.startswith(b"\x89PNG")
    assert client.get(f"/api/jobs/{job_id}/page/9").status_code == 404
    assert data["pages"] == 2  # 화면은 마지막 쪽에서 "다음 쪽"을 막는다

    rects = client.get(f"/api/jobs/{job_id}/highlights/F1").json()["rects"]
    assert len(rects) == 1 and rects[0]["page"] == 1
    assert rects[0]["x"] == pytest.approx(60 / 600, abs=0.002)
    assert rects[0]["y"] == pytest.approx((800 - 684 - 8) / 800, abs=0.01)
    assert client.get(f"/api/jobs/{job_id}/highlights/F9").status_code == 404

    body = {"finding_id": "F1", "verdict": "known"}
    assert client.post(f"/api/jobs/{job_id}/feedback", json=body, headers=HEAD).status_code == 200
    assert json.loads((jobs.path(job_id) / "feedback.json").read_text(encoding="utf-8")) == {"F1": "known"}
    assert client.get(f"/api/jobs/{job_id}/report").json()["feedback"] == {"F1": "known"}
    for wrong in ({"finding_id": "F1", "verdict": "maybe"}, {"finding_id": "F9", "verdict": "wrong"}):
        assert client.post(f"/api/jobs/{job_id}/feedback", json=wrong, headers=HEAD).status_code in (404, 422)
    assert client.post(f"/api/jobs/{job_id}/resume", headers=HEAD).status_code == 409

    # 서버를 다시 켜도 목록과 결과가 보인다
    again, _ = client_for(tmp_path, backend)
    assert again.get(f"/api/jobs/{job_id}").json()["status"] == "done"
    assert again.get(f"/api/jobs/{job_id}/report").status_code == 200


def test_highlights_follow_cropbox_and_ignore_hyphens_and_ellipsis(tmp_path):
    make_pdf(tmp_path / "c.pdf", crop=(30, 100, 570, 750))
    evidence = [{"page": 1, "quote": "We sur-veyed 312 adults ... “platform use”."}]
    rects = find_highlights(tmp_path / "c.pdf", evidence)
    assert len(rects) == 2 and rects[0]["x"] == pytest.approx((60 - 30) / 540, abs=0.002)
    assert rects[0]["y"] == pytest.approx((750 - 684 - 8) / 650, abs=0.01)
    assert find_highlights(tmp_path / "c.pdf", [{"page": 1, "quote": "this sentence is not in the paper"}]) == []


def test_upload_is_refused(tmp_path):
    client, jobs = client_for(tmp_path, FakeBackend(answers()), max_bytes=2000)
    pdf = make_pdf(tmp_path / "a.pdf", pages=1)
    assert upload(client, pdf, consent="false").status_code == 400
    assert client.post("/api/jobs", content=pdf, headers=HEAD).status_code == 400
    assert upload(client, b"hello, not a pdf").status_code == 400
    assert upload(client, b"%PDF-" + b"0" * 3000).status_code == 413
    # Content-Length 없이 흘려보내도 읽는 도중에 막는다
    assert upload(client, iter([b"%PDF-", b"0" * 1500, b"0" * 1500])).status_code == 413
    assert upload(client, pdf, headers={}).status_code == 403
    assert upload(client, pdf, headers={**HEAD, "Origin": "http://evil.example"}).status_code == 403
    assert upload(client, pdf, headers={**HEAD, "Origin": "null"}).status_code == 403
    assert client.get("/api/jobs", headers={"Host": "evil.example"}).status_code == 400
    assert list(jobs.runs.iterdir()) == []
    ok = upload(client, pdf, headers={**HEAD, "Origin": "http://testserver"}, name="..%5C..%5Cx.pdf")
    assert ok.status_code == 201 and ok.json()["filename"] == "x.pdf"
    jobs.wait_idle()


def test_bad_job_ids_and_headers(tmp_path):
    client, _ = client_for(tmp_path, FakeBackend(answers()))
    for bad in ("..", "%2e%2e", "..%5C..%5Cwork", "A" * 32, "0" * 31, "0" * 32):
        for suffix in ("", "/report", "/pdf", "/docx", "/page/1", "/highlights/F1"):
            assert client.get(f"/api/jobs/{bad}{suffix}").status_code in (400, 404), (bad, suffix)
    home = client.get("/")
    assert home.headers["x-content-type-options"] == "nosniff"
    assert home.headers["content-security-policy"].startswith("default-src 'self'")
    assert client.get("/static/app.js").status_code == 200 and client.get("/docs").status_code == 404
    for asset in ("style.css", "icon.svg", "Pretendard-Regular.subset.woff2"):
        assert client.get(f"/static/{asset}").status_code == 200, asset
    for path in STATIC.glob("*.js"):
        script = path.read_text(encoding="utf-8")
        assert not any(word in script for word in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write"))
    markup = (STATIC / "index.html").read_text(encoding="utf-8")
    assert "style=" not in markup and "data:" not in markup  # CSP(default-src 'self')가 막는다


def test_usage_limit_then_resume_reuses_finished_calls(tmp_path):
    backend = FakeBackend(answers(verify=[UsageLimitError("한도"), answers()["verify"]]))
    client, jobs = client_for(tmp_path, backend)
    job_id = upload(client, make_pdf(tmp_path / "a.pdf")).json()["id"]
    jobs.wait_idle()
    job = client.get(f"/api/jobs/{job_id}").json()
    assert job["status"] == "limit" and job["resumable"] and job["stages"]["verify"] == "failed"
    assert client.get(f"/api/jobs/{job_id}/report").status_code == 409
    resumed = client.post(f"/api/jobs/{job_id}/resume", headers=HEAD)
    assert resumed.status_code == 200 and "failed" not in resumed.json()["stages"].values()
    jobs.wait_idle()
    job = client.get(f"/api/jobs/{job_id}").json()
    assert job["status"] == "done" and set(job["stages"].values()) == {"done", "skipped"}
    stages = [c["stage"] for c in backend.calls]
    assert stages.count("analyze") == 1 and stages.count("review_methods") == 1 and stages.count("verify") == 2


def test_recheck_that_ran_is_shown_as_done(tmp_path):
    verdict = {"id": "M1", "status": "partial", "severity": "major", "reason": "보류"}
    backend = FakeBackend(answers(verify={"verdicts": [verdict]},
                                  recheck={"verdicts": [verdict | {"status": "supported"}]}))
    client, jobs = client_for(tmp_path, backend)
    job_id = upload(client, make_pdf(tmp_path / "a.pdf")).json()["id"]
    jobs.wait_idle()
    job = client.get(f"/api/jobs/{job_id}").json()
    assert [c["stage"] for c in backend.calls].count("recheck") == 1
    assert job["status"] == "done" and job["stages"]["recheck"] == "done"


def test_restart_marks_unfinished_job_and_resumes(tmp_path):
    client, jobs = client_for(tmp_path, FakeBackend(answers()))
    job_id, folder = jobs.new_folder()
    make_pdf(folder / "paper.pdf")
    stages = dict.fromkeys(["ingest", "analyze"], "running")
    (folder / "job.json").write_text(json.dumps({"id": job_id, "filename": "a.pdf", "created": 1, "status": "running",
                                                 "stages": stages, "error": "", "resumable": False}), encoding="utf-8")
    client, jobs = client_for(tmp_path, FakeBackend(answers()))
    assert client.get(f"/api/jobs/{job_id}").json()["status"] == "interrupted"
    assert client.post(f"/api/jobs/{job_id}/resume", headers=HEAD).status_code == 200
    jobs.wait_idle()
    assert client.get(f"/api/jobs/{job_id}").json()["status"] == "done"


def test_errors_stay_short_and_hide_manuscript(tmp_path, caplog):
    boom = FakeBackend(answers(analyze=RuntimeError("SECRET manuscript text")))
    client, jobs = client_for(tmp_path, boom)
    job_id = upload(client, make_pdf(tmp_path / "a.pdf")).json()["id"]
    jobs.wait_idle()
    job = client.get(f"/api/jobs/{job_id}").json()
    assert job["status"] == "failed" and "RuntimeError" in job["error"]
    assert "SECRET" not in json.dumps(job, ensure_ascii=False) and "SECRET" not in caplog.text

    scanned = upload(client, b"%PDF-1.4 broken").json()["id"]
    jobs.wait_idle()
    job = client.get(f"/api/jobs/{scanned}").json()
    assert job["status"] == "failed" and not job["resumable"] and "PDF" in job["error"]
    assert client.post(f"/api/jobs/{scanned}/resume", headers=HEAD).status_code == 409
