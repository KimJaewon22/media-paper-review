"""원고를 담는 고정 시스템 프롬프트. 공통 규칙은 prompts/system.md에 있다."""
import re

from ..paths import ROOT

PROMPTS = ROOT / "prompts"


def load_prompt(name: str) -> str:
    return (PROMPTS / f"{name}.md").read_text(encoding="utf-8")


def neutralize(text: str) -> str:
    """원고가 구분 태그를 흉내 내 데이터 영역을 빠져나가지 못하게 한다."""
    return re.sub(r"<(/?)(manuscript|page|task|data)\b", r"‹\1\2", text, flags=re.I)


def render_pages(pages: dict[int, str] | list[str]) -> str:
    if isinstance(pages, list):
        pages = {i: t for i, t in enumerate(pages, 1)}
    return "\n".join(f'<page n="{n}">\n{neutralize(t)}\n</page>' for n, t in sorted(pages.items()))


def system_text(pages, nonce: str = "") -> str:
    head, tail = load_prompt("system").split("{{MANUSCRIPT}}")
    return (f"[{nonce}]\n" if nonce else "") + head + "<manuscript>\n" + render_pages(pages) + "\n</manuscript>" + tail
