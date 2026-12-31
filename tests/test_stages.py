"""STAGES 표: 검사, 라우팅, 저장 키, 동의. LLM을 부르지 않는다."""
import json

import pytest
from fastapi.testclient import TestClient
from test_api import HEAD, answers, make_pdf, upload
from test_figure_stage import make_pdf as make_figure_pdf
from test_quick import PAGES, quick_answers

from paper_agent import settings
from paper_agent.api.app import create_app
from paper_agent.api.jobs import Jobs
from paper_agent.graph.quick import run_quick
from paper_agent.ingest.build import from_pages
from paper_agent.llm import auth, router
from paper_agent.llm.fake import FakeBackend
from paper_agent.llm.ledger import Ledger
from paper_agent.llm.router import Router
from paper_agent.report.render import to_markdown
from paper_agent.settings import OPUS, SONNET, STAGES, Stage


def test_defaults_are_the_old_values():
    assert settings.stage("quick", "single") == Stage("claude", OPUS, "high")
    assert settings.stage("quick", "verify") == settings.stage("precise", "verify") == Stage("claude", OPUS, "medium")
    assert settings.stage("precise", "review_media") == Stage("claude", OPUS, "medium", "high")
    assert settings.stage("precise", "repair") == Stage("claude", SONNET, "low")
    assert settings.required_clis("quick") == ("claude",) and settings.providers("precise") == ["Anthropic"]
    settings.validate_stages()


@pytest.mark.parametrize("key, row, word", [
    ("verify", Stage("claud", OPUS, "medium"), "모르는 CLI"),
    ("verify", Stage("claude", OPUS, "medum"), "추론 강도"),
    ("verify", Stage("codex", "", "max"), "추론 강도"),
    ("review_media", Stage("claude", OPUS, "medium", "hgih"), "추론 강도"),
    ("edit", Stage("claude", "", "medium"), "모델 이름"),
])
def test_wrong_table_is_refused_when_the_app_starts(tmp_path, monkeypatch, key, row, word):
    monkeypatch.setitem(STAGES, key, row)
    with pytest.raises(ValueError, match=word):
        create_app(tmp_path)


def test_a_cli_that_cannot_read_images_is_refused_for_figures(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "IMAGE_CLIS", ("claude",))
    monkeypatch.setitem(STAGES, "figures", Stage("codex", "", "medium"))
    with pytest.raises(ValueError, match="그림"):
        create_app(tmp_path)


def test_router_sends_each_stage_to_its_cli(tmp_path):
    made = []

    def factory(name):
        def make(ledger):
            made.append(name)
            return FakeBackend(quick_answers())
        return make
    table = STAGES | {"quick.verify": Stage("codex", "", "low")}
    sender = Router(Ledger(tmp_path / "l.sqlite"), "quick", table, {"claude": factory("claude"), "codex": factory("codex")})
    run_quick(from_pages(PAGES), tmp_path / "r", sender, stages=table)
    assert made == ["claude", "codex"]
    assert [c["stage"] for c in sender.made["claude"].calls] == ["single"]
    assert [(c["stage"], c["effort"]) for c in sender.made["codex"].calls] == [("verify", "low")]
    report = json.loads((tmp_path / "r" / "report.json").read_text(encoding="utf-8"))
    assert [(m["label"], m["cli_label"]) for m in report["models"]] == [("단일 검토", "Claude"), ("검증", "Codex")]
    assert "단계별 사용 모델" in to_markdown(report) and "Codex" in to_markdown(report)


def test_saved_answer_is_reused_only_for_the_same_model(tmp_path):
    first = FakeBackend(quick_answers())
    run_quick(from_pages(PAGES), tmp_path / "r", first)
    (tmp_path / "r" / "report.json").unlink()
    again = FakeBackend(quick_answers())
    run_quick(from_pages(PAGES), tmp_path / "r", again)
    assert again.calls == []
    for row in (Stage("claude", SONNET, "high"), Stage("codex", "", "high")):
        (tmp_path / "r" / "report.json").unlink()
        (tmp_path / "r" / "llm" / "count.json").unlink()  # 편당 상한은 이 시험의 대상이 아니다
        other = FakeBackend(quick_answers())
        run_quick(from_pages(PAGES), tmp_path / "r", other, stages=STAGES | {"quick.single": row})
        assert [c["stage"] for c in other.calls] == ["single"], row


def test_login_failure_stops_the_job_before_any_stage_is_saved(tmp_path, monkeypatch):
    """실제 경로(backend_factory 없음): 로그인 오류가 그림 읽기 실패로 저장되면 안 된다."""
    logged_in, fake = [False], FakeBackend(quick_answers() | {"figures": {"figures": []}})

    def factory(ledger):
        if not logged_in[0]:
            raise auth.AuthError("Claude 구독 로그인이 필요합니다.")
        return fake
    monkeypatch.setitem(router.FACTORIES, "claude", factory)
    jobs = Jobs(tmp_path, retriever_factory=lambda: None)
    job_id, folder = jobs.new_folder()
    make_figure_pdf(folder / "paper.pdf")
    jobs.submit(job_id, "a.pdf", "quick")
    jobs.wait_idle()
    job = jobs.get(job_id)
    assert job["status"] == "failed" and job["resumable"] and "로그인" in job["error"]
    assert not (folder / "figures.json").exists()
    logged_in[0] = True
    jobs.resume(job_id)
    jobs.wait_idle()
    assert jobs.get(job_id)["status"] == "done" and fake.calls[0]["stage"] == "figures"


def test_consent_follows_the_table(tmp_path, monkeypatch):
    app = create_app(tmp_path / "work", lambda: FakeBackend(answers()), lambda: None)
    client = TestClient(app)
    pdf = make_pdf(tmp_path / "a.pdf")
    job_id = upload(client, pdf).json()["id"]
    app.state.jobs.wait_idle()
    assert app.state.jobs.get(job_id)["providers"] == ["Anthropic"]
    monkeypatch.setitem(STAGES, "edit", Stage("codex", "", "medium"))
    assert client.get("/api/backends").json()["providers"] == {
        "unified": ["Anthropic"], "quick": ["Anthropic"], "precise": ["Anthropic", "OpenAI"]}
    assert upload(client, pdf).status_code == 409  # 동의한 곳이 지금 보낼 곳과 다르다
    ok = client.post("/api/jobs?consent=true&mode=precise&providers=Anthropic,OpenAI", content=pdf,
                     headers={**HEAD, "X-Filename": "a.pdf"})
    assert ok.status_code == 201
    app.state.jobs.wait_idle()
    job = app.state.jobs.get(job_id)
    app.state.jobs._write(job | {"status": "failed", "resumable": True})
    refused = client.post(f"/api/jobs/{job_id}/resume", headers=HEAD)
    assert refused.status_code == 409 and "다시 올려" in refused.json()["detail"]
