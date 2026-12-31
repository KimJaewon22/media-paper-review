"""`codex exec --json` 어댑터. 로그인되어 있을 때만 쓰며 원고를 매번 새로 보낸다.

모델을 비우면 Codex 기본 모델이다. 캐시는 확인하지 않는다(CacheGuard를 쓰지 않는다).
"""
import json
import re
import subprocess
import time

from ..settings import CALL_TIMEOUT
from . import auth
from .base import LLMError, Reply, UsageLimitError
from .claude_cli import PaperContext
from .codex_isolation import isolation_args
from .ledger import Ledger

DEFAULT_MODEL = "codex-default"  # 장부에 남기는 이름
_LIMIT = re.compile(r"(usage|rate|weekly|5-hour)\s*limit|limit reached|hit your .*limit|too many requests|\b429\b", re.I)


def parse_events(out: str) -> tuple[str, dict, list[str], bool]:
    """(마지막 답, 사용량, 오류 메시지, 끝까지 갔는지). 한 줄에 JSON 하나인 출력을 읽는다.

    `error` 이벤트는 다시 연결하는 중에도 나올 수 있어, 성공 여부는 turn.completed와 turn.failed로 본다."""
    text, usage, errors, completed, failed = "", {}, [], False, False
    for line in out.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not isinstance(event, dict):
            continue
        kind, item = event.get("type"), event.get("item") or {}
        if kind == "item.completed" and item.get("type") == "agent_message":
            text = item.get("text") or text
        elif kind == "turn.completed":
            completed = True
            u = event.get("usage") or {}
            cached = u.get("cached_input_tokens") or 0
            total = u.get("input_tokens")
            usage = {"input": None if total is None else total - cached, "read": cached, "output": u.get("output_tokens")}
        elif kind in ("error", "turn.failed"):
            failed = failed or kind == "turn.failed"
            errors.append(str(event.get("message") or (event.get("error") or {}).get("message") or ""))
    return text.strip(), usage, errors, completed and not failed


class CodexCli:
    name = "codex"

    def __init__(self, ledger: Ledger | None = None, runner=subprocess.run, check_auth: bool = True,
                 timeout: int = CALL_TIMEOUT):
        auth.reject_api_keys()
        if check_auth:
            ok, reason = auth.cli_auth("codex")
            if not ok:
                raise auth.AuthError(f"Codex 구독 로그인이 필요합니다 ({reason}).")
        self.exe = auth.find_cli("codex") or "codex"
        self.version = auth.cli_version("codex") if check_auth else "test"
        self.isolation = isolation_args(self.exe) if check_auth else []
        self.ledger, self.runner, self.timeout = ledger or Ledger(), runner, timeout
        self.limited = False

    def ask(self, context, task: str, *, stage: str, effort: str, run: str = "", prompt_version: str = "",
            model: str = "", images=()) -> Reply:
        context.check()
        prompt = context.file.read_text(encoding="utf-8") + "\n\n" + task
        if images:  # 파일 이름은 순서만 알려 주므로 쪽 번호를 글로 적는다
            prompt += "\n첨부 이미지는 차례로 원고 " + ", ".join(str(p) for p, _ in images) + "쪽이다."
        return self._call(prompt, stage, effort, model, run, prompt_version, context.hash[:16], images)

    def ask_plain(self, task: str, *, stage: str, effort: str = "low", model: str = "", run: str = "",
                  prompt_version: str = "") -> Reply:
        return self._call(task, stage, effort, model, run, prompt_version, "")

    def _call(self, prompt, stage, effort, model, run, prompt_version, context_hash, images=()) -> Reply:
        auth.reject_api_keys()
        if self.limited:
            raise UsageLimitError("Codex 사용 한도에 도달했습니다.")
        row = self.ledger.reserve(run=run, stage=stage, backend="codex", model=model or DEFAULT_MODEL, effort=effort,
                                  cli_version=self.version, prompt_version=prompt_version, context_hash=context_hash)
        started, status, error, usage = time.monotonic(), "failed", "", {}
        try:
            with PaperContext("") as empty:
                attached = []
                for page, png in images:
                    path = empty.dir / f"page-{page}.png"
                    path.write_bytes(png)
                    attached += ["-i", str(path)]
                result = self.runner(
                    [self.exe, "exec", "--json", "--skip-git-repo-check", "--ephemeral", "--ignore-user-config",
                     "--sandbox", "read-only", *self.isolation, *(["-m", model] if model else []),
                     *attached, "-c", f"model_reasoning_effort={effort}", "-"],
                    input=prompt.encode("utf-8"), capture_output=True, cwd=str(empty.dir), timeout=self.timeout,
                    check=False, env=auth.child_env())
            text, usage, errors, completed = parse_events(result.stdout.decode("utf-8", "strict"))
            if result.returncode != 0 or not completed or not text:
                message = " ".join(errors) or result.stderr.decode("utf-8", "replace")[-600:]
                if _LIMIT.search(message):
                    error, self.limited = "usage_limit", True
                    raise UsageLimitError("Codex 사용 한도에 도달했습니다.")
                error = f"exit {result.returncode}"
                raise LLMError(f"codex 실행 실패 ({error})")
            status = "ok"
            return Reply(text, usage, "", model or DEFAULT_MODEL, time.monotonic() - started)
        except subprocess.TimeoutExpired as exc:
            error = "timeout"
            raise LLMError("codex 응답 시간 초과", "timeout") from exc
        except UnicodeDecodeError as exc:
            error = "encoding"
            raise LLMError("CLI 출력이 UTF-8이 아닙니다.", "encoding") from exc
        except OSError as exc:
            error = type(exc).__name__
            raise LLMError(f"Codex CLI를 실행할 수 없습니다 ({error}).", "spawn") from exc
        finally:
            self.ledger.finish(row, status, usage, time.monotonic() - started, error)
