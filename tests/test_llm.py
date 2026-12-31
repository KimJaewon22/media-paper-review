import json
import subprocess
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import BaseModel

from paper_agent.llm import auth
from paper_agent.llm.base import BadOutput, LLMError, Reply, UsageLimitError, parse_or_repair
from paper_agent.llm.claude_cli import CacheGuard, ClaudeCli, PaperContext
from paper_agent.llm.codex_cli import CodexCli
from paper_agent.llm.fake import FakeBackend
from paper_agent.llm.ledger import CallCapReached, Ledger

TRICKY = "한글 漢字 β=.35 p≤.05 🙂 “따옴표”"


class Out(BaseModel):
    value: str


@pytest.fixture(autouse=True)
def no_keys(monkeypatch):
    for name in auth.KEY_ENV_VARS + auth.REROUTE_ENV_VARS:
        monkeypatch.delenv(name, raising=False)


def payload(text="ok", read=0, write=1000, **kw):
    body = {"result": text, "stop_reason": "end_turn", "total_cost_usd": 0.1,
            "usage": {"input_tokens": 5, "cache_read_input_tokens": read, "cache_creation_input_tokens": write,
                      "cache_creation": {"ephemeral_1h_input_tokens": write, "ephemeral_5m_input_tokens": 0},
                      "output_tokens": 7}} | kw
    return SimpleNamespace(returncode=0, stdout=json.dumps(body, ensure_ascii=False).encode(), stderr=b"")


def cli(tmp_path, runner, cap=10):
    return ClaudeCli(Ledger(tmp_path / "l.sqlite", cap), runner=runner, check_auth=False)


def test_call_shape_and_ledger(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDECODE", "1")
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "parent")
    monkeypatch.setenv("CLAUDE_EFFORT", "max")
    seen = {}

    def runner(args, **kw):
        seen.update(args=args, **kw)
        seen["system"] = Path(args[args.index("--system-prompt-file") + 1]).read_text(encoding="utf-8")
        return payload(kw["input"].decode("utf-8"))

    backend = cli(tmp_path, runner)
    with PaperContext("원고 " + TRICKY) as ctx:
        reply = backend.ask(ctx, TRICKY, stage="analyze", effort="low", run="t/1")
        folder = ctx.dir
    assert reply.text == TRICKY and seen["system"].endswith(TRICKY)
    assert not folder.exists()
    assert not {"CLAUDECODE", "CLAUDE_EFFORT", "CLAUDE_CODE_SESSION_ID"} & set(seen["env"])
    assert "--no-session-persistence" in seen["args"] and "--json-schema" not in seen["args"]
    row = backend.ledger.rows("t/")[0]
    assert row["cache_write_1h"] == 1000 and row["output_tokens"] == 7 and row["status"] == "ok"
    assert TRICKY not in json.dumps(row, ensure_ascii=False)


def test_api_key_is_refused(tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    with pytest.raises(auth.AuthError):
        cli(tmp_path, None)


def test_auth_classification_fails_closed():
    good = {"loggedIn": True, "authMethod": "claude.ai", "apiProvider": "firstParty"}
    assert auth.classify("claude", json.dumps(good))[0]
    assert not auth.classify("claude", json.dumps(good | {"authMethod": "console"}))[0]
    assert not auth.classify("claude", "?")[0]
    assert not auth.classify("codex", "Logged in using an API key")[0]


def test_failures_count_toward_cap(tmp_path):
    def boom(args, **kw):
        raise subprocess.TimeoutExpired(args, 1)

    backend = cli(tmp_path, boom, cap=2)
    for _ in range(2):
        with pytest.raises(LLMError):
            backend.ask_plain("x", stage="s")
    with pytest.raises(CallCapReached):
        backend.ask_plain("x", stage="s")
    assert [r["error"] for r in backend.ledger.rows()] == ["timeout", "timeout"]


def test_cap_holds_under_threads(tmp_path):
    ledger, results = Ledger(tmp_path / "l.sqlite", 5), []

    def work():
        try:
            results.append(ledger.reserve())
        except CallCapReached:
            results.append(None)

    threads = [threading.Thread(target=work) for _ in range(12)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert ledger.total() == 5 and results.count(None) == 7


def test_usage_limit_is_distinct(tmp_path):
    bad = payload("You've hit your usage limit", is_error=True)
    bad.returncode = 1
    with pytest.raises(UsageLimitError):
        cli(tmp_path, lambda *a, **k: bad).ask_plain("x", stage="s")


def test_cleanup_refuses_other_folder(tmp_path):
    other = tmp_path / "other"
    other.mkdir()
    ctx = PaperContext("x")
    own, ctx.dir = ctx.dir, other
    with pytest.raises(LLMError):
        ctx.close()
    assert other.exists() and own.exists()
    ctx.dir = own
    ctx.close()
    assert not own.exists()


def test_context_removed_on_exception():
    with pytest.raises(ValueError):
        with PaperContext("x") as ctx:
            raise ValueError
    assert not ctx.dir.exists()


def test_changed_context_is_refused(tmp_path):
    with PaperContext("x") as ctx:
        ctx.file.write_text("y", encoding="utf-8")
        with pytest.raises(LLMError):
            cli(tmp_path, None).ask(ctx, "t", stage="s", effort="low")


def test_cache_guard_stops_after_two_misses():
    guard = CacheGuard()
    guard.observe("k", {"read": 0, "write_1h": 1000})
    guard.observe("k", {"read": 100})
    guard.before_call("k")
    guard.observe("k", {"read": 900})
    guard.observe("k", {"read": 100})
    guard.observe("k", {"read": 100})
    assert len(guard.warnings) == 3
    with pytest.raises(LLMError):
        guard.before_call("k")


def test_repair_once_and_truncation():
    fake = FakeBackend({"repair": {"value": "ok"}})
    out, extra = parse_or_repair(fake, Reply('{"valu": "ok"}'), Out)
    assert out.value == "ok" and extra == 1
    with pytest.raises(BadOutput) as err:
        parse_or_repair(fake, Reply('{"value": "o'), Out)
    assert err.value.reason == "truncated"
    with pytest.raises(BadOutput):
        parse_or_repair(fake, Reply('{"value": "ok"}', stop_reason="max_tokens"), Out)
    assert len(fake.calls) == 1


def events(text=None, *, error=None, usage=None):
    rows = [{"type": "thread.started"}]
    if text is not None:
        rows.append({"type": "item.completed", "item": {"type": "agent_message", "text": text}})
    rows.append({"type": "turn.failed", "error": {"message": error}} if error else {"type": "turn.completed", "usage": usage or {}})
    return "\n".join(json.dumps(r) for r in rows).encode()


def codex(tmp_path, stdout, seen=None, returncode=0, stderr=b""):
    def runner(args, **kw):
        if seen is not None:
            seen.update(args=args, **kw)
        return SimpleNamespace(returncode=returncode, stdout=stdout, stderr=stderr)
    return CodexCli(Ledger(tmp_path / "l.sqlite"), runner=runner, check_auth=False)


def test_codex_adapter_records_model_and_usage(tmp_path):
    seen = {}
    usage = {"input_tokens": 100, "cached_input_tokens": 40, "output_tokens": 7}
    backend = codex(tmp_path, events(TRICKY, usage=usage), seen)
    with PaperContext("원고") as ctx:
        assert backend.ask(ctx, "과제", stage="verify", effort="medium", model="some-model").text == TRICKY
        backend.ask(ctx, "과제", stage="verify", effort="medium")
    assert seen["input"].decode().startswith("원고") and "read-only" in seen["args"] and "--json" in seen["args"]
    assert "-m" not in seen["args"]  # 모델을 비우면 Codex 기본 모델
    first, second = backend.ledger.rows()
    assert (first["model"], first["input_tokens"], first["cache_read"], first["output_tokens"]) == ("some-model", 60, 40, 7)
    assert second["model"] == "codex-default"


def test_codex_reconnect_error_does_not_discard_the_answer(tmp_path):
    rows = [{"type": "error", "message": "stream disconnected, retrying"},
            {"type": "item.completed", "item": {"type": "agent_message", "text": "답"}},
            {"type": "turn.completed", "usage": {}}]
    backend = codex(tmp_path, "\n".join(map(json.dumps, rows)).encode())
    assert backend.ask_plain("t", stage="repair", effort="low").text == "답"


@pytest.mark.parametrize("stdout, returncode", [(events(error="You've hit your usage limit. Try again later."), 1),
                                                 (b"", 1)])
def test_codex_usage_limit(tmp_path, stdout, returncode):
    backend = codex(tmp_path, stdout, returncode=returncode, stderr=b"stream error: 429 Too Many Requests")
    for _ in range(2):
        with pytest.raises(UsageLimitError):
            backend.ask_plain("t", stage="repair", effort="low")
    assert backend.ledger.total() == 1


def test_codex_failure_is_not_a_limit(tmp_path):
    backend = codex(tmp_path, b"", returncode=2, stderr=b"unknown flag")
    with pytest.raises(LLMError) as err:
        backend.ask_plain("t", stage="repair", effort="low")
    assert err.value.reason == "cli_error"


def test_no_more_calls_after_usage_limit(tmp_path):
    backend = cli(tmp_path, lambda *a, **k: payload("You've hit your usage limit", is_error=True))
    with PaperContext("p") as ctx:
        for _ in range(3):
            with pytest.raises(UsageLimitError):
                backend.ask(ctx, "t", stage="s", effort="low")
    assert backend.ledger.total() == 1


def test_usage_limit_passes_on_the_reset_time(tmp_path):
    text = "You've hit your limit · resets 3pm (Asia/Seoul)"
    backend = cli(tmp_path, lambda *a, **k: payload(text, is_error=True))
    with PaperContext("p") as ctx, pytest.raises(UsageLimitError, match=r"3pm \(Asia/Seoul\)"):
        backend.ask(ctx, "t", stage="s", effort="low")
