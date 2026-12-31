"""백엔드 공통 형식, JSON 추출과 검증, 1회 수리."""
import json
import re
from dataclasses import dataclass, field
from typing import Protocol, TypeVar

from pydantic import BaseModel, ValidationError

T = TypeVar("T", bound=BaseModel)


class LLMError(RuntimeError):
    def __init__(self, message: str, reason: str = "cli_error"):
        super().__init__(message)
        self.reason = reason


class UsageLimitError(LLMError):
    """구독 한도. 끝난 호출은 저장되어 있으므로 나중에 이어서 실행한다."""

    def __init__(self, message: str):
        super().__init__(message, "usage_limit")


@dataclass
class Reply:
    text: str
    usage: dict = field(default_factory=dict)
    stop_reason: str = ""
    model: str = ""
    seconds: float = 0.0
    session_id: str = ""


class Backend(Protocol):
    def ask(self, context, task: str, *, stage: str, effort: str, run: str = "", prompt_version: str = "") -> Reply: ...

    def ask_plain(self, task: str, *, stage: str, effort: str = "low", model: str = "", run: str = "",
                  prompt_version: str = "") -> Reply: ...


class BadOutput(LLMError):
    def __init__(self, message: str, reason: str):
        super().__init__(message, reason)


def extract_json(reply: Reply):
    """마지막 최상위 JSON을 꺼낸다. 잘린 답은 형식 오류와 구분한다."""
    if reply.stop_reason in ("max_tokens", "length", "model_context_window_exceeded"):
        raise BadOutput("답이 길이 제한으로 잘렸습니다.", "truncated")
    text = reply.text.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```\s*$", text, re.S)
    if fence:
        text = fence.group(1).strip()
    start = min((i for i in (text.find("{"), text.find("[")) if i >= 0), default=-1)
    if start < 0:
        raise BadOutput("JSON이 없습니다.", "no_json")
    try:
        value, _ = json.JSONDecoder(strict=False).raw_decode(text[start:])
        return value
    except json.JSONDecodeError as exc:
        truncated = text.rstrip()[-1:] not in "}]"
        raise BadOutput(f"JSON 형식 오류: {exc.msg}", "truncated" if truncated else "bad_json") from exc


def parse(reply: Reply, model: type[T]) -> T:
    try:
        return model.model_validate(extract_json(reply))
    except ValidationError as exc:
        issues = "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()[:8])
        raise BadOutput("스키마 불일치: " + issues, "schema") from exc


REPAIR = """아래 JSON을 고쳐라. 내용(문장, 숫자, 인용문)은 한 글자도 바꾸거나 더하지 말고 형식만 맞춘다.
오류: {error}
필요한 JSON 스키마:
{schema}
<broken>
{text}
</broken>
고친 JSON만 출력한다."""


def parse_or_repair(backend: Backend, reply: Reply, model: type[T], *, run: str = "", allow_repair=True) -> tuple[T, int]:
    """(결과, 추가 호출 수). 잘린 답은 수리로 살릴 수 없으므로 바로 실패시킨다."""
    try:
        return parse(reply, model), 0
    except BadOutput as exc:
        if exc.reason == "truncated" or not allow_repair:
            raise
        schema = json.dumps(model.model_json_schema(), ensure_ascii=False)
        fixed = backend.ask_plain(REPAIR.format(error=exc, schema=schema, text=reply.text), stage="repair", run=run)
        return parse(fixed, model), 1
