"""통합 검토를 화면 API와 작업 실행에 연결한 부분, 그리고 예전 보고서 열기. LLM, 네트워크, 임베딩 모델을 쓰지 않는다."""
import io
import json

import pytest
from docx import Document
from test_api import HEAD, QUOTE, answers, client_for, make_pdf
from test_figure_stage import LINE, READ
from test_figure_stage import make_pdf as make_figure_pdf
from test_own_app import compared, finish, prior_pdf, report, resume, send
from test_share import report as old_report

from paper_agent.api import jobs as jobs_module
from paper_agent.api.app import STATIC
from paper_agent.graph import unified as unified_module
from paper_agent.llm.base import UsageLimitError
from paper_agent.llm.fake import FakeBackend
from paper_agent.report.render import blocks, to_html
from paper_agent.report.share import build
from paper_agent.settings import UNIFIED_CALLS_PER_PAPER

STAGES = ["ingest", "figures", "retrieve", "base", "route", "expert_methods", "expert_theory", "verify", "finalize"]


def finding(claim, quote=QUOTE, page=1):
    return {"category": "sampling", "severity": "major", "title": claim, "claim": claim,
            "evidence": [{"page": page, "quote": quote}], "fix": {"action": "고친다"}}


def fake(quote=QUOTE, **over):
    base = {"title": "T", "summary": "S", "design_types": ["survey"], "core_claims": [{"id": "K1", "page": 1, "claim": "platform use and trust"}],
            "findings": [finding("첫 문제", quote)]}
    verdicts = {"verdicts": [{"id": i, "status": "supported", "severity": "major", "reason": "확인"} for i in ("B1", "M1", "T1")]}
    return FakeBackend({"base": base, "verify": verdicts, "expert_methods": {"findings": [finding("방법 문제", quote)]},
                        "expert_theory": {"findings": []}} | over)


def route(monkeypatch, *experts):
    for name in ("methods", "theory"):
        rows = [f"{name} 이유"] if name in experts else []
        monkeypatch.setattr(unified_module, f"{name}_reasons", lambda *a, rows=rows: rows)


def upload(client, content, query="&mode=unified"):
    return client.post(f"/api/jobs?consent=true{query}", content=content, headers={**HEAD, "X-Filename": "a.pdf"})


def called(backend):
    return sorted(c["stage"] for c in backend.calls)


@pytest.mark.parametrize("experts", [(), ("methods",), ("methods", "theory")])
def test_unused_experts_are_skipped(tmp_path, monkeypatch, experts):
    route(monkeypatch, *experts)
    backend = fake()
    client, jobs = client_for(tmp_path, backend)
    created = upload(client, make_pdf(tmp_path / "a.pdf"))
    assert created.json()["mode"] == "unified" and list(created.json()["stages"]) == STAGES
    job_id, job = finish(client, jobs, created)
    skipped = {"figures"} | {f"expert_{n}" for n in ("methods", "theory") if n not in experts}
    assert job["status"] == "done", job["error"]
    assert job["stages"] == {name: "skipped" if name in skipped else "done" for name in STAGES}
    assert called(backend) == sorted(["base", "verify", *(f"expert_{n}" for n in experts)])
    data = report(client, job_id)["report"]
    assert data["mode"] == "unified" and [r["expert"] for r in data["routing"]] == list(experts)
    text = " ".join(str(b[1]) for b in blocks(data))
    assert "통합 검토" in text and "빠졌을 수 있는 문헌" in text
    assert ("methods 이유" in text) == ("methods" in experts)
    assert ("추가 전문가를 고르지 않았습니다" in text) == (not experts)
    docx = client.get(f"/api/jobs/{job_id}/docx")
    assert "추가로 고른 전문가" in "\n".join(p.text for p in Document(io.BytesIO(docx.content)).paragraphs)


def test_failed_expert_still_gives_a_report(tmp_path, monkeypatch):
    route(monkeypatch, "methods")
    client, jobs = client_for(tmp_path, fake(expert_methods=RuntimeError("x")))
    job_id, job = finish(client, jobs, upload(client, make_pdf(tmp_path / "a.pdf")))
    data = report(client, job_id)["report"]
    assert job["status"] == "done" and data["findings"] and any("방법·통계 전문가" in t for t in data["not_checked"])


@pytest.mark.parametrize("stage", ["base", "expert_methods", "verify"])
def test_limit_then_resume(tmp_path, monkeypatch, stage):
    route(monkeypatch, "methods", "theory")
    backend = fake()
    good = backend.answers[stage]
    backend.answers[stage] = [UsageLimitError("한도"), UsageLimitError("한도"), good] if stage.startswith("expert") else [
        UsageLimitError("한도"), good]
    client, jobs = client_for(tmp_path, backend)
    job_id, job = finish(client, jobs, upload(client, make_pdf(tmp_path / "a.pdf")))
    assert job["status"] == "limit" and job["resumable"]
    assert client.get(f"/api/jobs/{job_id}/report").status_code == 409
    _, job = resume(client, jobs, job_id)
    assert job["status"] == "done", job["error"]
    # 한도에 걸렸다가 다시 부른 전문가가 '건너뜀'으로 보이면 안 된다
    assert {k for k, v in job["stages"].items() if v != "done"} == {"figures"}
    assert called(backend).count("expert_theory") == 1


def test_figures_retriever_and_pdf_reach_the_review(tmp_path, monkeypatch):
    route(monkeypatch)
    seen, real = {}, jobs_module.run_unified

    def spy(*args, **kw):
        seen.update(kw)
        return real(*args, **kw)

    monkeypatch.setattr(jobs_module, "run_unified", spy)
    client, jobs = client_for(tmp_path, fake(LINE, figures=READ))
    monkeypatch.setattr(jobs, "_retriever", lambda: None)
    pdf = make_figure_pdf(tmp_path / "a.pdf").read_bytes()
    job_id, job = finish(client, jobs, upload(client, pdf))
    assert job["status"] == "done", job["error"]
    assert job["stages"]["figures"] == "done"
    assert seen["pdf"] == jobs.path(job_id) / "paper.pdf" and "retriever" in seen and report(client, job_id)["report"]["llm_calls"] == 3


def test_compare_after_unified_uses_base_claims(tmp_path, monkeypatch):
    route(monkeypatch, "methods", "theory")
    backend = fake(compare_own=compared())
    client, jobs = client_for(tmp_path, backend)
    paper, prior = make_pdf(tmp_path / "p.pdf"), prior_pdf(tmp_path / "q.pdf")
    caps = []
    real = jobs_module.PaperCalls

    def calls(*args, **kw):
        caps.append(kw["cap"])
        return real(*args, **kw)

    monkeypatch.setattr(jobs_module, "PaperCalls", calls)
    job_id, job = finish(client, jobs, send(client, paper, [prior], mode="unified"))
    assert job["compare"]["state"] == "done" and backend.calls[-1]["stage"] == "compare_own"
    assert "platform use and trust" in backend.calls[-1]["task"]
    assert caps == [UNIFIED_CALLS_PER_PAPER + 1]  # 그림을 읽을 수 있는 작업의 심사 상한 + 비교 1회
    assert job["stages"]["compare"] == "done"


def test_backends_lists_unified(tmp_path):
    client, _ = client_for(tmp_path, FakeBackend(answers()))
    view = client.get("/api/backends").json()
    assert view["providers"]["unified"] == ["Anthropic"] and view["required_compare"]["unified"] == ["claude"]


@pytest.mark.parametrize("mode", ["quick", "precise", None])
def test_old_reports_open_and_export(tmp_path, mode):
    client, jobs = client_for(tmp_path, FakeBackend(answers()), browser=lambda: None)
    job_id, folder = jobs.new_folder()
    make_pdf(folder / "paper.pdf")
    saved = old_report(mode=mode)
    if mode is None:
        del saved["mode"]
    job = {"id": job_id, "filename": "a.pdf", "created": 1, "status": "done", "stages": {}, "error": "", "resumable": False}
    (folder / "job.json").write_text(json.dumps(job | ({"mode": mode} if mode else {})), encoding="utf-8")
    (folder / "report.json").write_text(json.dumps(saved), encoding="utf-8")
    data = client.get(f"/api/jobs/{job_id}/report").json()["report"]
    assert data["findings"] and "routing" not in data
    assert client.get(f"/api/jobs/{job_id}/docx").status_code == 200
    page = client.get(f"/api/jobs/{job_id}/share/print").text
    assert "지적제목 1번" in page and "추가로 고른 전문가" not in page
    assert "추가로 고른 전문가" not in to_html(data)
    assert not any(k == "h2" and "전문가" in t for k, t, *_ in build(data, day=__import__("datetime").date(2026, 1, 1)).appendix)


def test_quick_is_the_default_because_unified_missed_the_bar(tmp_path):
    client, jobs = client_for(tmp_path, FakeBackend(answers()))
    created = upload(client, make_pdf(tmp_path / "a.pdf"), query="")
    assert created.json()["mode"] == "quick" == jobs_module.NEW_MODE
    jobs.wait_idle()
    assert 'const NEW_MODE = "quick";' in (STATIC / "app.js").read_text(encoding="utf-8")


def test_screen_offers_quick_by_default_and_precise_but_not_unified():
    page = (STATIC / "index.html").read_text(encoding="utf-8")
    script = (STATIC / "app.js").read_text(encoding="utf-8")
    assert page.count('name="mode"') == 2 and 'value="quick" checked' in page and 'value="precise"' in page
    assert 'value="unified"' not in page and page.count("검토 시작</button>") == 1
    assert "LLM을 2회" in page and "최대 5회" not in page and "더 정확" not in page + script
    for key in STAGES:
        assert f'"{key}"' in script, key
