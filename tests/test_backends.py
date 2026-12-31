"""CLI 연결 상태와 시작 차단. 설치된 CLI는 부르지 않는다."""
import json

import pytest
from fastapi.testclient import TestClient
from test_api import HEAD, answers, make_pdf

from paper_agent.api.app import create_app
from paper_agent.llm import status
from paper_agent.llm.fake import FakeBackend

SECRET = "someone@example.com sk-secret-token"


@pytest.mark.parametrize("installed, auth_result, state", [
    (True, (True, ""), "연결됨"),
    (True, (False, "not_logged_in"), "로그인 필요"),
    (False, (False, "not_installed"), "설치 필요"),
    (True, (False, "api_key_login"), "API 키 로그인이라 사용 안 함"),
    (True, (False, "status_failed"), "확인 실패"),
    (True, (False, "unknown_auth"), "확인 실패"),
])
def test_states(monkeypatch, installed, auth_result, state):
    monkeypatch.setattr(status, "find_cli", lambda name: name if installed else None)
    monkeypatch.setattr(status, "cli_auth", lambda name: auth_result)
    rows = status.CliStatus().get()
    assert rows["claude"]["state"] == state and rows["codex"]["login"] == "codex login"


def test_api_key_env_and_broken_cli_do_not_crash_or_leak(monkeypatch):
    def refuse():
        raise status.AuthError(SECRET)
    monkeypatch.setattr(status, "reject_api_keys", refuse)
    row = status.check_one("claude")
    assert row["reason"] == "api_key_env" and SECRET not in json.dumps(row)
    monkeypatch.setattr(status, "reject_api_keys", lambda: None)

    def boom(name):
        raise OSError(SECRET)
    monkeypatch.setattr(status, "cli_version", boom)
    row = status.check_one("claude")
    assert row["ok"] and row["version"] == "" and SECRET not in json.dumps(row)


def test_cache_and_refresh():
    calls, clock = [], [0.0]

    def check(name):
        calls.append(name)
        return {"name": name, "label": name, "installed": True, "ok": True, "version": "", "reason": "", "login": ""}
    cached = status.CliStatus(check=check, ttl=60, now=lambda: clock[0])
    cached.get()
    cached.get()
    assert len(calls) == 2
    cached.get(refresh=True)
    clock[0] = 100
    cached.get()
    assert len(calls) == 6


def test_start_and_resume_are_blocked_without_cli(tmp_path, monkeypatch):
    ok = {"claude": (False, "not_logged_in"), "codex": (True, "")}
    monkeypatch.setattr(status, "cli_auth", lambda name: ok[name])
    app = create_app(tmp_path / "work", lambda: FakeBackend(answers()), lambda: None)
    client = TestClient(app)
    pdf = make_pdf(tmp_path / "a.pdf")
    refused = client.post("/api/jobs?consent=true&mode=quick", content=pdf, headers={**HEAD, "X-Filename": "a.pdf"})
    assert refused.status_code == 409 and "Claude CLI: 로그인 필요" in refused.json()["detail"]
    assert list(app.state.jobs.runs.iterdir()) == []

    body = client.get("/api/backends").json()
    assert body["required"]["quick"] == ["claude"] and {b["state"] for b in body["backends"]} == {"로그인 필요", "연결됨"}
    assert client.post("/api/backends/refresh").status_code == 403  # X-Paper-Agent 없이는 CLI를 다시 돌리지 않는다

    job_id, folder = app.state.jobs.new_folder()
    (folder / "job.json").write_text(json.dumps({"id": job_id, "filename": "a", "created": 1, "status": "failed",
                                                 "mode": "quick", "stages": {}, "resumable": True}), encoding="utf-8")
    assert client.post(f"/api/jobs/{job_id}/resume", headers=HEAD).status_code == 409
    ok["claude"] = (True, "")
    assert client.post("/api/backends/refresh", headers=HEAD).status_code == 200
    assert client.post(f"/api/jobs/{job_id}/resume", headers=HEAD).status_code == 200
    app.state.jobs.wait_idle()
