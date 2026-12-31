"""선행연구 PDF 비교를 앱의 작업 실행과 API에 연결한 부분. LLM, 네트워크, 임베딩 모델을 쓰지 않는다."""
import json
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient
from reportlab.pdfgen import canvas
from test_api import FILLER, HEAD, QUOTE, answers, client_for, make_pdf

from paper_agent.api import app as app_module
from paper_agent.api import jobs as jobs_module
from paper_agent.api.app import create_app
from paper_agent.graph import quick as quick_module
from paper_agent.llm.auth import AuthError
from paper_agent.llm.base import UsageLimitError
from paper_agent.llm.fake import FakeBackend
from paper_agent.llm.ledger import CallCapReached
from paper_agent.settings import CALLS_PER_PAPER, QUICK_CALLS_PER_PAPER, STAGES, Stage

THEIRS = "The sample consisted of 143 university students from one campus."
JOB_KEYS = {"id", "filename", "created", "status", "mode", "providers", "stages", "error", "resumable", "retry_at"}


def prior_pdf(path, first=THEIRS, pages=1):
    c = canvas.Canvas(str(path), pagesize=(600, 800))
    for _ in range(pages):
        c.setFont("Helvetica", 10)
        for i, line in enumerate([first] + [FILLER] * 8 if first else []):
            c.drawString(60, 700 - i * 16, line)
        c.showPage()
    c.save()
    return path.read_bytes()


def compared(paper="P1", **over):
    return {"items": [{"paper_id": paper, "kind": "different", "aspect": "sample", "text": "표본이 다르다",
                       "manuscript_page": 1, "manuscript_quote": QUOTE, "prior_page": 1, "prior_quote": THEIRS} | over]}


def fake(compare=None, **over):
    found = answers()["review_methods"]["findings"]
    single = {"title": "T", "summary": "총평", "strengths": [], "design_types": ["survey"], "findings": found}
    verdicts = {"verdicts": [{"id": i, "status": "supported", "severity": "major", "reason": "확인"} for i in ("A1", "M1")]}
    return FakeBackend(answers(single=single, verify=verdicts, compare_own=compared() if compare is None else compare) | over)


def send(client, paper, priors, *, mode="quick", names=None, sizes=None, query="&prior_consent=true", count=None,
         body=None, providers="Anthropic"):
    names = names or [f"선행, 연구 {i}.pdf" for i in range(1, len(priors) + 1)]
    sizes = [len(paper), *map(len, priors)] if sizes is None else sizes
    return client.post(
        f"/api/jobs?consent=true&mode={mode}&providers={providers}&prior={len(priors) if count is None else count}{query}",
        content=paper + b"".join(priors) if body is None else body,
        headers={**HEAD, "X-Filename": quote("원고.pdf"), "X-Sizes": ",".join(map(str, sizes)),
                 "X-Prior-Names": ",".join(quote(n, safe="") for n in names)})


def called(backend, stage=None):
    stages = [c["stage"] for c in backend.calls]
    return stages if stage is None else stages.count(stage)


def finish(client, jobs, response):
    assert response.status_code == 201, response.text
    jobs.wait_idle()
    job_id = response.json()["id"]
    return job_id, client.get(f"/api/jobs/{job_id}").json()


def report(client, job_id):
    response = client.get(f"/api/jobs/{job_id}/report")
    assert response.status_code == 200
    return response.json()


def resume(client, jobs, job_id):
    response = client.post(f"/api/jobs/{job_id}/resume", headers=HEAD)
    assert response.status_code == 200, response.text
    jobs.wait_idle()
    return response.json(), client.get(f"/api/jobs/{job_id}").json()


@pytest.fixture
def paper(tmp_path):
    return make_pdf(tmp_path / "paper.pdf")


@pytest.fixture
def prior(tmp_path):
    return prior_pdf(tmp_path / "prior.pdf")


@pytest.mark.parametrize("mode,stages", [
    ("quick", ["ingest", "figures", "single", "verify", "finalize"]),
    ("precise", ["ingest", "analyze", "retrieve", "figures", "review_theory", "review_methods", "review_media", "verify",
                 "recheck", "edit", "finalize"])])
def test_without_prior_nothing_changes(tmp_path, paper, mode, stages):
    backend = fake()
    client, jobs = client_for(tmp_path, backend)
    created = client.post(f"/api/jobs?consent=true&mode={mode}", content=paper, headers={**HEAD, "X-Filename": "a.pdf"})
    assert set(created.json()) == JOB_KEYS | {"updated"}
    job_id, job = finish(client, jobs, created)
    assert set(job) == JOB_KEYS | {"updated", "times", "spent"} and list(job["stages"]) == stages
    assert job["status"] == "done" and not job["resumable"]
    assert len(backend.calls) == (2 if mode == "quick" else 6) and not called(backend, "compare_own")
    assert report(client, job_id)["compare"] is None
    assert not any((jobs.path(job_id) / n).exists() for n in ("prior", "compare.json", "own_papers"))


@pytest.mark.parametrize("mode", ["quick", "precise"])
def test_compare_runs_once_after_the_review(tmp_path, paper, prior, mode):
    backend = fake()
    client, jobs = client_for(tmp_path, backend)
    other = prior_pdf(tmp_path / "b.pdf", "Another study interviewed nine editors in Busan.")
    job_id, job = finish(client, jobs, send(client, paper, [prior, other], mode=mode))
    folder = jobs.path(job_id)
    assert (folder / "paper.pdf").read_bytes() == paper
    assert [(folder / "prior" / f"P{i}.pdf").read_bytes() for i in (1, 2)] == [prior, other]
    assert job["filename"] == "원고.pdf" and job["status"] == "done" and not job["resumable"]
    assert job["prior"] == [{"file": "선행, 연구 1.pdf", "stored": "prior/P1.pdf"},
                            {"file": "선행, 연구 2.pdf", "stored": "prior/P2.pdf"}]
    assert job["compare"] == {"state": "done", "message": ""}
    assert list(job["stages"])[-1] == "compare" and set(job["stages"].values()) <= {"done", "skipped"}
    assert called(backend)[-1] == "compare_own" and called(backend, "compare_own") == 1
    # 정밀 검토는 원고 분석이 찾은 핵심 주장으로, 빠른 검토는 초록으로 조각을 고른다
    assert ("platform use and trust" in backend.calls[-1]["task"]) == (mode == "precise")

    data = report(client, job_id)
    assert data["compare"]["state"] == "done" and "compare" not in data["report"]
    first, second = data["compare"]["result"]["papers"]
    assert first["file"] == "선행, 연구 1.pdf" and first["items"][0]["prior"] == {"page": 1, "quote": THEIRS}
    assert second["items"] == []
    assert data["report"]["llm_calls"] == len(backend.calls) - 1


def test_scanned_and_broken_prior_are_reported_and_the_rest_is_compared(tmp_path, paper, prior):
    backend = fake(compared("P2"))
    client, jobs = client_for(tmp_path, backend)
    scan = prior_pdf(tmp_path / "scan.pdf", "")
    job_id, job = finish(client, jobs, send(client, paper, [scan, prior, b"%PDF-1.4 broken"],
                                            names=["scan.pdf", "ok.pdf", "broken.pdf"]))
    result = report(client, job_id)["compare"]["result"]
    assert job["status"] == "done" and [s["file"] for s in result["skipped"]] == ["scan.pdf", "broken.pdf"]
    assert "스캔" in result["skipped"][0]["reason"]
    assert [p["file"] for p in result["papers"]] == ["ok.pdf"] and len(result["papers"][0]["items"]) == 1

    job_id, job = finish(client, jobs, send(client, paper, [scan]))
    data = report(client, job_id)["compare"]
    assert data["state"] == "done" and data["result"]["status"] == "no_papers" and data["message"]
    assert called(backend, "compare_own") == 1 and not job["resumable"]


def test_bad_uploads_are_refused_and_leave_nothing(tmp_path, paper, prior):
    backend = fake()
    client, jobs = client_for(tmp_path, backend, max_bytes=20_000)
    n, m = len(paper), len(prior)
    assert max(n, m) < 20_000
    long = prior_pdf(tmp_path / "long.pdf", "", pages=201)
    client_big, jobs_big = client_for(tmp_path / "big", backend)

    def refused(response, status, text=""):
        assert response.status_code == status and text in response.json()["detail"], response.text
        assert list(jobs.runs.iterdir()) == [] and list(jobs_big.runs.iterdir()) == []

    refused(send(client, paper, [prior] * 6), 400, "최대 5편")
    refused(send(client, paper, [prior], count=-1), 400)
    for query in ("", "&prior_consent=false"):
        refused(send(client, paper, [prior], query=query), 400, "선행연구 본문도 외부로 전송")
    refused(send(client, paper, [prior], sizes=[n]), 400)
    refused(send(client, paper, [prior], names=["a.pdf", "b.pdf"]), 400)
    for bad in ("0", "-1", "x", "²", "9" * 5000, ""):
        refused(send(client, paper, [prior], sizes=[n, quote(bad)]), 400)
    refused(send(client, paper, [prior], sizes=[n, 20_001]), 413)
    refused(send(client, paper, [prior], sizes=[n, m - 1]), 400, "크기")  # Content-Length가 합계보다 크다
    refused(send(client, paper, [prior], sizes=[n, m - 1], body=iter([paper, prior])), 400, "크기")
    refused(send(client, paper, [prior], sizes=[n, m + 1]), 400, "크기")
    refused(send(client, paper, [prior, b"not a pdf"]), 400, "2번째 선행연구")
    refused(send(client, b"not a pdf", [prior]), 400, "PDF 파일이 아닙니다")
    refused(send(client_big, paper, [prior, b"%PDF-1.4 broken", long]), 400, "3번째 선행연구가 200쪽")
    assert not backend.calls


def test_body_is_split_by_size_whatever_the_chunks_are(tmp_path, paper, prior):
    client, jobs = client_for(tmp_path, fake())
    whole = paper + prior + prior
    chunks = iter([whole[:7], whole[7:len(paper) + 3], whole[len(paper) + 3:-1], whole[-1:]])
    job_id, _ = finish(client, jobs, send(client, paper, [prior, prior], body=chunks, names=["..\\..\\x.pdf", ""]))
    folder = jobs.path(job_id)
    assert [(folder / p).read_bytes() for p in ("paper.pdf", "prior/P1.pdf", "prior/P2.pdf")] == [paper, prior, prior]
    assert [p["file"] for p in jobs.get(job_id)["prior"]] == ["x.pdf", "선행연구 2.pdf"]


def test_consent_and_login_follow_the_compare_row(tmp_path, paper, prior, monkeypatch):
    monkeypatch.setitem(STAGES, "compare_own", Stage("codex", "", "medium"))
    client, jobs = client_for(tmp_path, fake(UsageLimitError("한도")))
    view = client.get("/api/backends").json()
    assert view["providers"]["quick"] == ["Anthropic"] and view["required"]["quick"] == ["claude"]
    assert view["providers_compare"] == dict.fromkeys(("unified", "quick", "precise"), ["Anthropic", "OpenAI"])
    assert view["required_compare"] == dict.fromkeys(("unified", "quick", "precise"), ["claude", "codex"])
    assert send(client, paper, [prior]).status_code == 409  # Anthropic에만 동의했다
    job_id, job = finish(client, jobs, send(client, paper, [prior], providers="Anthropic,OpenAI"))
    assert job["providers"] == ["Anthropic", "OpenAI"]
    jobs._write(job | {"providers": ["Anthropic"]})
    refused = client.post(f"/api/jobs/{job_id}/resume", headers=HEAD)
    assert refused.status_code == 409 and "다시 올려" in refused.json()["detail"]

    monkeypatch.setattr("paper_agent.llm.status.cli_auth", lambda name: (name == "claude", "not_logged_in"))
    client, jobs = client_for(tmp_path / "b", fake())
    refused = send(client, paper, [prior], providers="Anthropic,OpenAI")
    assert refused.status_code == 409 and "Codex" in refused.json()["detail"] and not list(jobs.runs.iterdir())
    finish(client, jobs, client.post("/api/jobs?consent=true&mode=quick", content=paper, headers=HEAD))  # 선행연구가 없으면 필요 없다


@pytest.mark.parametrize("mode", ["quick", "precise"])
def test_failed_compare_still_gives_the_report(tmp_path, paper, prior, mode, caplog):
    for i, broken in enumerate(("JSON이 아닌 답", RuntimeError("SECRET prior text"))):
        backend = fake("x")
        backend.answers["compare_own"] = broken
        client, jobs = client_for(tmp_path / str(i), backend)
        job_id, job = finish(client, jobs, send(client, paper, [prior], mode=mode))
        assert job["status"] == "done" and not job["resumable"] and job["stages"]["compare"] == "done"
        data = report(client, job_id)
        assert data["report"]["findings"] and data["compare"]["result"]["status"] == "failed"
        assert "실패" in data["compare"]["message"]
        assert called(backend, "compare_own") == 1 and "repair" not in called(backend)
        assert "SECRET" not in json.dumps([job, data], ensure_ascii=False) and "SECRET" not in caplog.text
        assert client.post(f"/api/jobs/{job_id}/resume", headers=HEAD).status_code == 409


@pytest.mark.parametrize("mode", ["quick", "precise"])
def test_limit_then_resume_repeats_only_the_compare(tmp_path, paper, prior, mode):
    backend = fake([UsageLimitError("Claude 사용 한도에 도달했습니다."), CallCapReached("상한", 40, 1_800_000_000.0), compared()])
    client, jobs = client_for(tmp_path, backend)
    job_id, job = finish(client, jobs, send(client, paper, [prior], mode=mode))
    reviewed = len(backend.calls) - 1
    before = (jobs.path(job_id) / "report.json").read_bytes()
    assert job["status"] == "done" and job["resumable"] and job["stages"]["compare"] == "failed"
    data = report(client, job_id)["compare"]
    assert data["state"] == "blocked" and "한도" in data["message"] and data["result"] is None
    assert not (jobs.path(job_id) / "compare.json").exists()

    queued, job = resume(client, jobs, job_id)
    assert queued["compare"] == {"state": "pending", "message": ""} and queued["stages"]["compare"] == "pending"
    assert job["status"] == "done" and job["resumable"] and job["retry_at"] == 1_800_000_000.0
    assert "40회" in job["compare"]["message"]

    _, job = resume(client, jobs, job_id)
    assert job["status"] == "done" and not job["resumable"] and job["retry_at"] is None
    assert job["stages"]["compare"] == "done" and report(client, job_id)["compare"]["result"]["status"] == "ok"
    assert called(backend)[reviewed:] == ["compare_own"] * 3
    assert (jobs.path(job_id) / "report.json").read_bytes() == before
    assert client.post(f"/api/jobs/{job_id}/resume", headers=HEAD).status_code == 409


def test_review_stopped_by_the_limit_resumes_through_the_compare(tmp_path, paper, prior):
    backend = fake(verify=[UsageLimitError("한도"), fake().answers["verify"]])
    client, jobs = client_for(tmp_path, backend)
    job_id, job = finish(client, jobs, send(client, paper, [prior]))
    assert job["status"] == "limit" and job["compare"]["state"] == "pending" and job["stages"]["compare"] == "pending"
    assert client.get(f"/api/jobs/{job_id}/report").status_code == 409
    _, job = resume(client, jobs, job_id)
    assert job["status"] == "done" and job["compare"]["state"] == "done"
    assert called(backend) == ["single", "verify", "verify", "compare_own"]


def test_login_errors_never_hide_the_report(tmp_path, paper, prior):
    login = AuthError("Claude 구독 로그인이 필요합니다.")
    # 로그인 오류를 상한보다 많이 겪어도 다시 할 수 있다
    backend, broken = fake([login] * 5 + [compared()]), []

    def factory():
        if broken:
            raise broken[0]
        return backend
    app = create_app(tmp_path / "work", factory, lambda: None)
    client, jobs = TestClient(app), app.state.jobs
    job_id, job = finish(client, jobs, send(client, paper, [prior]))
    for error in (None, login, RuntimeError("SECRET"), None, None, None):
        assert job["status"] == "done" and job["resumable"] and job["compare"]["state"] == "blocked"
        assert report(client, job_id)["report"]["findings"] and "SECRET" not in job["compare"]["message"]
        broken[:] = [error] if error else []
        _, job = resume(client, jobs, job_id)
    broken.clear()
    assert job["compare"]["state"] == "blocked"
    _, job = resume(client, jobs, job_id)
    assert job["compare"]["state"] == "done" and called(backend, "single") == 1


def test_save_error_and_late_review_error_keep_the_report(tmp_path, paper, prior, monkeypatch):
    backend, real, full = fake(), jobs_module.write_json, [True]

    def write(path, value):
        if path.name == "compare.json" and full[0]:
            raise OSError("disk full")
        real(path, value)
    monkeypatch.setattr(jobs_module, "write_json", write)
    real_quick = jobs_module.run_quick

    def late(*args, **kw):
        real_quick(*args, **kw)
        raise PermissionError("cleanup")
    monkeypatch.setattr(jobs_module, "run_quick", late)  # 보고서를 저장한 뒤의 정리 오류
    client, jobs = client_for(tmp_path, backend)
    job_id, job = finish(client, jobs, send(client, paper, [prior]))
    assert job["status"] == "done" and job["compare"]["state"] == "blocked" and "OSError" in job["compare"]["message"]
    full[0] = False
    _, job = resume(client, jobs, job_id)
    assert job["compare"]["state"] == "done" and called(backend, "compare_own") == 1  # 받은 답을 다시 쓴다


def test_restart_during_the_compare_keeps_the_report(tmp_path, paper, prior):
    backend = fake()
    client, jobs = client_for(tmp_path, backend)
    job_id, job = finish(client, jobs, send(client, paper, [prior]))
    folder = jobs.path(job_id)
    (folder / "compare.json").unlink()
    for saved in folder.glob("llm/compare_own-*.json"):
        saved.unlink()
    (folder / "llm" / "count.json").write_text("5", encoding="utf-8")  # 부르는 도중에 꺼져 횟수만 남았다
    jobs._write(job | {"status": "running", "started": 1, "compare": {"state": "pending", "message": ""},
                       "stages": job["stages"] | {"finalize": "running", "compare": "pending"}})

    client, jobs = client_for(tmp_path, backend)
    job = client.get(f"/api/jobs/{job_id}").json()
    assert job["status"] == "done" and job["resumable"] and job["error"] == ""
    assert job["stages"]["finalize"] == "done" and job["stages"]["compare"] == "failed"
    data = report(client, job_id)
    assert data["compare"]["state"] == "blocked" and "서버가 꺼져" in data["compare"]["message"]
    _, job = resume(client, jobs, job_id)
    assert job["compare"]["state"] == "done"
    assert called(backend) == ["single", "verify", "compare_own", "compare_own"]


def test_restart_before_the_report_is_still_interrupted(tmp_path, paper, prior):
    client, jobs = client_for(tmp_path, fake())
    job_id, job = finish(client, jobs, send(client, paper, [prior]))
    (jobs.path(job_id) / "report.json").unlink()
    jobs._write(job | {"status": "running"})
    client, _ = client_for(tmp_path, fake())
    assert client.get(f"/api/jobs/{job_id}").json()["status"] == "interrupted"


def test_old_job_without_compare_fields_opens(tmp_path, paper):
    client, jobs = client_for(tmp_path, fake())
    job_id, job = finish(client, jobs, client.post("/api/jobs?consent=true&mode=quick", content=paper, headers=HEAD))
    old = {k: v for k, v in job.items() if k not in ("providers", "retry_at", "times", "spent")}
    (jobs.path(job_id) / "job.json").write_text(json.dumps(old), encoding="utf-8")
    client, _ = client_for(tmp_path, fake())
    data = report(client, job_id)
    assert data["compare"] is None and data["report"]["findings"]
    assert client.get(f"/api/jobs/{job_id}/docx").status_code == 200
    assert client.post(f"/api/jobs/{job_id}/resume", headers=HEAD).status_code == 409


def test_compare_has_one_call_of_its_own(tmp_path, paper, prior, monkeypatch):
    """심사가 상한을 다 써도 비교 1회는 남아 있고, 심사의 상한은 늘지 않는다."""
    caps = []
    real = jobs_module.PaperCalls
    monkeypatch.setattr(jobs_module, "PaperCalls", lambda *a, **kw: caps.append(kw["cap"]) or real(*a, **kw))
    client, jobs = client_for(tmp_path, fake())
    for mode in ("quick", "precise"):
        finish(client, jobs, send(client, paper, [prior], mode=mode))
    assert caps == [QUICK_CALLS_PER_PAPER + 1, CALLS_PER_PAPER + 1]

    job_id, folder = jobs.new_folder()  # 그림을 읽지 않는 옛 규칙의 작업은 심사 상한이 1회 적다
    (folder / "paper.pdf").write_bytes(paper)
    (folder / "prior").mkdir()
    (folder / "prior" / "P1.pdf").write_bytes(prior)
    with monkeypatch.context() as old:
        old.setitem(jobs_module.MODES, "quick", ("ingest", "single", "verify", "finalize"))
        jobs.submit(job_id, "a.pdf", "quick", ["b.pdf"])
        jobs.wait_idle()
    assert caps[-1] == QUICK_CALLS_PER_PAPER and jobs.get(job_id)["compare"]["state"] == "done"

    for module in (quick_module, jobs_module):
        monkeypatch.setattr(module, "QUICK_CALLS_PER_PAPER", 2)  # 심사 2회로 상한이 다 찬다
    _, job = finish(client, jobs, send(client, paper, [prior]))
    assert job["compare"] == {"state": "done", "message": ""}


def test_shared_copies_receive_the_compare(tmp_path, paper, prior, monkeypatch):
    seen, marked = [], []
    real = app_module.build_share
    monkeypatch.setattr(app_module, "build_share", lambda *a, **kw: seen.append(kw["compare"]) or real(*a, **kw))
    monkeypatch.setattr(app_module, "find_highlights", lambda path, evidence: marked.append(evidence) or [])
    monkeypatch.setattr(app_module.share_pdf, "print_pdf", lambda *a, **kw: b"")
    monkeypatch.setattr(app_module.share_pdf, "finish", lambda *a, **kw: b"%PDF-")
    mine = "H1: Platform use is positively related to trust in news."
    backend = fake([UsageLimitError("한도"), compared(manuscript_quote=mine)])
    client, jobs = client_for(tmp_path, backend, browser=lambda: "browser")
    job_id, _ = finish(client, jobs, send(client, paper, [prior]))
    assert client.get(f"/api/jobs/{job_id}/docx").status_code == 200
    assert seen[-1]["status"] == "blocked" and "한도" in seen[-1]["message"]
    resume(client, jobs, job_id)
    assert client.get(f"/api/jobs/{job_id}/share/print").status_code == 200
    assert seen[-1] == report(client, job_id)["compare"]["result"]
    url = f"/api/jobs/{job_id}/share/pdf?manuscript=true"
    assert client.post(url, headers=HEAD).status_code == client.post(url + "&brief=true", headers=HEAD).status_code == 200
    assert {"page": 1, "quote": mine} in marked[0] and marked[1] == [{"page": 1, "quote": QUOTE}]

    job_id, _ = finish(client, jobs, client.post("/api/jobs?consent=true&mode=quick", content=paper, headers=HEAD))
    assert client.get(f"/api/jobs/{job_id}/docx").status_code == 200 and seen[-1] is None


def test_loaded_embedder_and_router_are_used_for_the_compare(tmp_path, paper, prior, monkeypatch):
    from paper_agent.llm import router
    from paper_agent.rag.embed import HashEmbedder

    backend, made = fake(), []
    monkeypatch.setitem(router.FACTORIES, "claude", lambda ledger: made.append("claude") or backend)
    monkeypatch.setitem(router.FACTORIES, "codex", lambda ledger: made.append("codex") or backend)
    monkeypatch.setitem(STAGES, "compare_own", Stage("codex", "", "low"))

    class Index:
        embedder = HashEmbedder()
    app = create_app(tmp_path / "work", None, Index)
    client, jobs = TestClient(app), app.state.jobs
    job_id, job = finish(client, jobs, send(client, paper, [prior], providers="Anthropic,OpenAI"))
    result = report(client, job_id)["compare"]["result"]
    assert made == ["claude", "claude", "codex"]  # 심사용과 비교용을 따로 만든다
    assert result["status"] == "ok" and not any("BM25" in w for w in result["warnings"])
    assert backend.calls[-1]["effort"] == "low"


def test_broken_call_can_be_resumed_and_the_report_stays_readable(tmp_path, paper, prior):
    """호출 실패는 비교만 다시 할 수 있고, 비교가 도는 동안에도 보고서는 열린다."""
    seen = {}

    def during(task):
        job_id = next(iter(jobs.runs.iterdir())).name
        data = report(client, job_id)
        seen["during"] = (bool(data["report"]["findings"]), data["compare"]["state"])
        seen["docx"] = client.get(f"/api/jobs/{job_id}/docx").status_code
        return compared()

    backend = fake([None, during])
    client, jobs = client_for(tmp_path / "w", backend)
    job_id, job = finish(client, jobs, send(client, paper, [prior]))
    assert job["status"] == "done" and job["resumable"] and report(client, job_id)["compare"]["state"] == "blocked"
    before = len(backend.calls)
    assert client.post(f"/api/jobs/{job_id}/resume", headers=HEAD).status_code == 200
    jobs.wait_idle()
    assert seen == {"during": (True, "pending"), "docx": 200}
    assert report(client, job_id)["compare"]["result"]["status"] == "ok" and len(backend.calls) == before + 1

