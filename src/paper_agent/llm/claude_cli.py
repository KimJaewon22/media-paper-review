"""`claude -p` 어댑터. 원고는 시스템 프롬프트 파일에 한 번만 쓰고 모든 호출이 공유한다."""
import base64
import hashlib
import json
import re
import subprocess
import tempfile
import threading
import time
from pathlib import Path

from ..settings import CALL_TIMEOUT, MAX_OUTPUT_TOKENS, STAGES
from . import auth
from .base import LLMError, Reply, UsageLimitError
from .ledger import Ledger

PREFIX = "paper-agent-"
BASE_ARGS = ["-p", "--output-format", "json", "--tools", "", "--setting-sources", "", "--strict-mcp-config"]
_LIMIT = re.compile(r"(usage|session|weekly|5-hour|rate)\s*limit|limit reached|hit your .*limit", re.I)
_RESETS = re.compile(r"\bresets?\s+(?:at\s+)?([\w :,./()+-]{1,40})", re.I)


class PaperContext:
    """논문 한 편의 고정된 system.txt. 처리 도중 바뀌면 캐시가 깨지므로 호출마다 해시를 확인한다.

    폴더 정리는 TemporaryDirectory에 맡긴다. 자기가 만든 폴더만 정리하고, 경로가 바뀌어 있으면 거부한다.
    """

    def __init__(self, system_text: str):
        self._temp = tempfile.TemporaryDirectory(prefix=PREFIX)
        self.dir = Path(self._temp.name)
        self.file = self.dir / "system.txt"
        data = system_text.encode("utf-8")
        self.file.write_bytes(data)
        self.hash = hashlib.sha256(data).hexdigest()

    def check(self) -> None:
        if hashlib.sha256(self.file.read_bytes()).hexdigest() != self.hash:
            raise LLMError("system.txt가 실행 도중 바뀌었습니다.", "context_changed")

    def close(self) -> None:
        if self.dir != Path(self._temp.name):
            raise LLMError("이 실행이 만든 임시 폴더가 아니어서 정리하지 않습니다.", "foreign_folder")
        self._temp.cleanup()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


class CacheGuard:
    """같은 원고의 두 번째 호출부터 캐시 읽기가 원고의 80% 미만이면 경고, 2회 연속이면 중단."""

    def __init__(self, floor: float = 0.8):
        self.floor, self.size, self.misses, self.warnings = floor, {}, {}, []
        self.lock = threading.Lock()

    def observe(self, key: str, usage: dict) -> None:
        with self.lock:
            read = usage.get("read") or 0
            written = (usage.get("write_5m") or 0) + (usage.get("write_1h") or 0)
            if key not in self.size:
                self.size[key] = read + written
                return
            if read >= self.floor * self.size[key]:
                self.misses[key] = 0
                return
            self.misses[key] = self.misses.get(key, 0) + 1
            self.warnings.append(f"캐시 읽기 {read} / 기준 {self.size[key]}")

    def before_call(self, key: str) -> None:
        if self.misses.get(key, 0) >= 2:
            raise LLMError("캐시가 2회 연속 적중하지 않아 멈췄습니다.", "cache_miss")


def parse_usage(payload: dict) -> dict:
    u = payload.get("usage") or {}
    split = u.get("cache_creation") or {}
    total = u.get("cache_creation_input_tokens") or 0
    hour = split.get("ephemeral_1h_input_tokens") or 0
    return {"input": u.get("input_tokens"), "write_1h": hour,
            "write_5m": split.get("ephemeral_5m_input_tokens", total - hour),
            "read": u.get("cache_read_input_tokens"), "output": u.get("output_tokens"),
            "cost": payload.get("total_cost_usd")}


def image_message(task: str, images) -> str:
    """stream-json 입력 한 줄. 이미지(쪽 번호, PNG)마다 앞에 쪽 번호를 적고 과제는 마지막에 둔다."""
    content = []
    for page, png in images:
        content += [{"type": "text", "text": f"원고 {page}쪽"},
                    {"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                                 "data": base64.b64encode(png).decode("ascii")}}]
    content.append({"type": "text", "text": task})
    return json.dumps({"type": "user", "message": {"role": "user", "content": content}}, ensure_ascii=False) + "\n"


def result_payload(out: str, stream: bool) -> dict:
    """답 하나의 JSON. stream-json은 여러 줄이며 그중 마지막 result 줄이다."""
    rows = []
    for line in out.splitlines() if stream else [out]:
        try:
            value = json.loads(line)
        except ValueError:
            continue
        rows += value if isinstance(value, list) else [value]
    if not stream and len(rows) == 1:
        return rows[0]
    return next((p for p in reversed(rows) if isinstance(p, dict) and p.get("type") == "result"), {})


class ClaudeCli:
    name = "claude"

    def __init__(self, ledger: Ledger | None = None, guard: CacheGuard | None = None, runner=subprocess.run,
                 check_auth: bool = True, timeout: int = CALL_TIMEOUT):
        auth.reject_api_keys()
        if check_auth:
            ok, reason = auth.cli_auth("claude")
            if not ok:
                raise auth.AuthError(f"Claude 구독 로그인이 필요합니다 ({reason}).")
        self.exe = auth.find_cli("claude") or "claude"
        self.version = auth.cli_version("claude") if check_auth else "test"
        self.ledger = ledger or Ledger()
        self.guard = guard or CacheGuard()
        self.runner, self.timeout = runner, timeout
        self.limited = False  # 한도에 걸리면 이 실행에서는 더 부르지 않는다. 재개는 새 인스턴스로 한다

    def ask(self, context: PaperContext, task: str, *, stage: str, effort: str, run: str = "",
            prompt_version: str = "", model: str = "", extra_args=(), images=()) -> Reply:
        model = model or STAGES["analyze"].model
        context.check()
        key = context.hash + model
        self.guard.before_call(key)
        args = ["--model", model, "--effort", effort, "--system-prompt-file", str(context.file),
                "--no-session-persistence", *extra_args]
        reply = self.call(args, task, context.dir, stage, model, effort, run, prompt_version, context.hash[:16], images)
        if not images:  # 이미지를 붙인 호출은 원고 캐시를 그대로 읽는다고 볼 수 없어 감시에서 뺀다
            self.guard.observe(key, reply.usage)
        return reply

    def ask_plain(self, task: str, *, stage: str, effort: str = "low", model: str = "", run: str = "",
                  prompt_version: str = "") -> Reply:
        """원고 없는 호출(형식 수리, 표기 통일)."""
        model = model or STAGES["repair"].model
        with PaperContext("지시한 형식 작업만 한다. 설명을 덧붙이지 않는다.") as ctx:
            args = ["--model", model, "--effort", effort, "--system-prompt-file", str(ctx.file),
                    "--no-session-persistence"]
            return self.call(args, task, ctx.dir, stage, model, effort, run, prompt_version, "")

    def call(self, args, task, cwd, stage, model, effort, run="", prompt_version="", context_hash="",
             images=()) -> Reply:
        auth.reject_api_keys()
        if self.limited:
            raise UsageLimitError("Claude 사용 한도에 도달했습니다.")
        row = self.ledger.reserve(run=run, stage=stage, backend="claude", model=model, effort=effort,
                                  cli_version=self.version, prompt_version=prompt_version, context_hash=context_hash)
        started = time.monotonic()
        status, usage, error, used_model = "failed", {}, "", ""
        base, sent = BASE_ARGS, task
        if images:  # 이미지는 stream-json 입력으로만 보낼 수 있다. 도구는 켜지 않는다
            at = base.index("--output-format")
            base = [*base[:at], "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
                    *base[at + 2:]]
            sent = image_message(task, images)
        try:
            result = self.runner(
                [self.exe, *base, *args], input=sent.encode("utf-8"), capture_output=True, cwd=str(cwd),
                timeout=self.timeout, check=False,
                env=auth.child_env({"CLAUDE_CODE_MAX_OUTPUT_TOKENS": str(MAX_OUTPUT_TOKENS)}))
            out = result.stdout.decode("utf-8", "strict")
            payload = result_payload(out, bool(images))
            usage = parse_usage(payload)
            models = list(payload.get("modelUsage") or {})
            used_model = models[0] if len(models) == 1 else ""
            if result.returncode != 0 or payload.get("is_error") or not isinstance(payload.get("result"), str):
                message = str(payload.get("result") or result.stderr.decode("utf-8", "replace"))[-300:]
                if _LIMIT.search(message):
                    error, self.limited = "usage_limit", True
                    when = _RESETS.search(message)
                    raise UsageLimitError("Claude 사용 한도에 도달했습니다."
                                          + (f" CLI가 알린 재개 시각: {when[1].strip()}" if when else ""))
                error = f"exit {result.returncode} {payload.get('subtype', '')}".strip()
                raise LLMError(f"claude 실행 실패 ({error})")
            status = "ok"
            reply = Reply(payload["result"], usage, payload.get("stop_reason") or "", used_model or model,
                          time.monotonic() - started)
            reply.session_id = payload.get("session_id", "")
            return reply
        except subprocess.TimeoutExpired as exc:
            error = "timeout"
            raise LLMError("claude 응답 시간 초과", "timeout") from exc
        except UnicodeDecodeError as exc:
            error = "encoding"
            raise LLMError("CLI 출력이 UTF-8이 아닙니다.", "encoding") from exc
        except OSError as exc:
            error = type(exc).__name__
            raise LLMError(f"Claude CLI를 실행할 수 없습니다 ({error}).", "spawn") from exc
        finally:
            self.ledger.finish(row, status, usage, time.monotonic() - started, error, used_model)
