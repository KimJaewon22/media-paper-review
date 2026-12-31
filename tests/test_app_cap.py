"""평가용 누계 상한과 앱의 하루 상한은 따로 센다."""
import sqlite3
from datetime import datetime

import pytest
from test_api import HEAD, answers, client_for, make_pdf, upload

from paper_agent.llm.fake import FakeBackend
from paper_agent.llm.ledger import CallCapReached, Ledger

NOON = datetime(2027, 3, 5, 12, 0).timestamp()
MIDNIGHT = datetime(2027, 3, 6, 0, 0).timestamp()


def test_app_and_eval_are_counted_separately(tmp_path):
    path = tmp_path / "l.sqlite"
    evaluation, app = Ledger(path, 2), Ledger(path, 3, scope="app", now=lambda: NOON)
    for _ in range(3):
        app.reserve(run="job")
    evaluation.reserve(run="A/x")
    evaluation.reserve(run="A/y")
    assert evaluation.total() == 2 and app.total() == 3 and app.remaining() == 0
    with pytest.raises(CallCapReached) as stop:
        app.reserve(run="job")
    assert stop.value.reset_at == MIDNIGHT
    with pytest.raises(CallCapReached) as stop:
        evaluation.reserve(run="A/z")
    assert stop.value.reset_at is None


def test_app_cap_resets_the_next_day(tmp_path):
    clock = [NOON]
    app = Ledger(tmp_path / "l.sqlite", 1, scope="app", now=lambda: clock[0])
    app.reserve(run="job")
    clock[0] = MIDNIGHT - 1
    assert app.remaining() == 0
    clock[0] = MIDNIGHT
    assert app.remaining() == 1
    app.reserve(run="job")


def test_old_ledger_rows_stay_in_the_eval_total(tmp_path):
    path = tmp_path / "old.sqlite"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE calls(id INTEGER PRIMARY KEY, started REAL, run TEXT, stage TEXT, backend TEXT, model TEXT,"
                   "effort TEXT, cli_version TEXT, prompt_version TEXT, context_hash TEXT, input_tokens INTEGER,"
                   "cache_write_5m INTEGER, cache_write_1h INTEGER, cache_read INTEGER, output_tokens INTEGER, cost_usd REAL,"
                   "seconds REAL, status TEXT, error TEXT)")
        db.execute("INSERT INTO calls(started, run, status) VALUES(?, 'A/x', 'ok')", (NOON,))
    db.close()
    assert Ledger(path).total() == 1 and Ledger(path, 40, scope="app", now=lambda: NOON).total() == 0


class Capped(FakeBackend):
    """장부에 예약하고 답하는 가짜 백엔드."""
    ledger = None

    def ask(self, context, task, **kw):
        self.ledger.reserve(run=kw.get("run", ""), stage=kw["stage"])
        return super().ask(context, task, **kw)


def test_screen_shows_when_the_app_can_be_used_again(tmp_path):
    backend = Capped(answers())
    client, jobs = client_for(tmp_path, backend)
    clock = [NOON]
    backend.ledger = jobs.ledger = Ledger(tmp_path / "l.sqlite", 3, scope="app", now=lambda: clock[0])
    usage = client.get("/api/usage").json()
    assert usage == {"used": 0, "cap": 3, "remaining": 3, "reset_at": MIDNIGHT}
    job_id = upload(client, make_pdf(tmp_path / "a.pdf")).json()["id"]
    jobs.wait_idle()
    job = client.get(f"/api/jobs/{job_id}").json()
    assert job["status"] == "limit" and job["resumable"] and job["retry_at"] == MIDNIGHT
    assert "3회" in job["error"] and "3월 6일 00:00" in job["error"]
    assert client.get("/api/usage").json()["remaining"] == 0
    clock[0], jobs.ledger.cap = MIDNIGHT, 40
    assert client.post(f"/api/jobs/{job_id}/resume", headers=HEAD).json()["retry_at"] is None
    jobs.wait_idle()
    assert client.get(f"/api/jobs/{job_id}").json()["status"] == "done"


def test_app_uses_its_own_daily_ledger(tmp_path):
    _, jobs = client_for(tmp_path, FakeBackend(answers()))
    assert (jobs.ledger.scope, jobs.ledger.cap) == ("app", 40) and Ledger(tmp_path / "x.sqlite").cap == 150
