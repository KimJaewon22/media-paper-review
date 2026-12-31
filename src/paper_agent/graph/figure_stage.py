"""그림 읽기 단계의 실행과, 지적의 그림 근거를 저장된 읽기 결과와 맞춰 보는 코드."""
import logging
import re
from pathlib import Path

from ..ingest.figures import FigurePages, find_figures, render_figure_page
from ..llm.base import UsageLimitError
from ..llm.context import load_prompt
from ..llm.ledger import CallCapReached
from ..schema import FigureEvidence, Finding
from .calls import PaperCalls
from .figures import (
    NOT_A_VALUE,
    RULES,
    FigureReadings,
    check_readings,
    figure_key,
    figures_data,
    figures_task,
    numbers,
)

logger = logging.getLogger(__name__)
# 값을 눈대중으로 읽었을 때 어긋남을 단정할 수 없는 분류
NUMERIC = ("results_consistency", "statistics")
MISMATCH = re.compile(r"다르|다른 |불일치|어긋|맞지 않|일치하지")  # 분류가 무엇이든 어긋남을 말하는 지적


def read_figures(pdf: Path, pages: dict[int, str], calls: PaperCalls, task_of, version: str, progress) -> dict:
    """{"status": "none" | "ok" | "failed", "found", "checked"}. 한도 오류만 밖으로 던진다."""
    try:
        found = find_figures(pdf)
    except Exception as exc:  # noqa: BLE001 - 그림을 못 찾아도 검토는 계속한다
        logger.warning("figure search failed: %s", type(exc).__name__)
        return {"status": "failed", "found": FigurePages().model_dump(), "checked": None}
    if not found.pages:
        return {"status": "none", "found": found.model_dump(), "checked": None}
    progress("figures")
    try:
        images = [(n, render_figure_page(pdf, n)) for n in found.numbers]
        out = calls.ask("figures", task_of(figures_task(found)), FigureReadings, version, images=images, repair=False)
        checked = check_readings(out, found.numbers, pages, found)
    except (UsageLimitError, CallCapReached):
        raise
    except Exception as exc:  # noqa: BLE001
        logger.warning("figure reading failed: %s", type(exc).__name__)
        return {"status": "failed", "found": found.model_dump(), "checked": None}
    return {"status": "ok", "found": found.model_dump(), "checked": checked.model_dump()}


def prompt_data(saved: dict | None) -> dict | None:
    """심사와 검증에 넘길 그림 자료. 그림이 없으면 None이라 과제 글이 그림 기능이 없을 때와 같다."""
    if not saved or saved["status"] == "none":
        return None
    checked = saved["checked"]
    return figures_data(_checked(checked), FigurePages.model_validate(saved["found"]))


def _checked(value):
    from .figures import CheckedReadings

    return CheckedReadings.model_validate(value) if value else None


def guide() -> str:
    """<data> 바깥에 붙이는 지시."""
    return load_prompt("figure_use").replace("{{RULES}}", RULES)


def _exact(reading: dict) -> set:
    return {n for v in reading["values"] if v["precision"] == "exact" for n in numbers(v["value"]) | numbers(v["label"])}


def grounded(finding: Finding, saved: dict | None) -> list[FigureEvidence]:
    """실제로 읽은 그림을 가리키는 근거만 남긴다. precision은 심사위원의 말이 아니라 읽기 결과로 정한다."""
    readings = ((saved or {}).get("checked") or {}).get("figures") or []
    out = []
    for item in finding.figure_evidence:
        here = [r for r in readings if r["page"] == item.page]
        match = next((r for r in here if r["figure"] == figure_key(item.figure)), None)
        if match is None and not figure_key(item.figure) and len(here) == 1:
            match = here[0]
        if match is None or not item.reading:
            continue
        # "그림 1", "3쪽"은 값이 아니다. 그림의 정확한 값이 하나는 있고, 나머지는 확인된 인용문의 수치여야 한다
        told, sure = numbers(NOT_A_VALUE.sub(" ", item.reading)), _exact(match)
        quoted = numbers(" ".join(e.quote for e in finding.evidence))
        exact = bool(told & sure) and told <= sure | quoted
        out.append(FigureEvidence(figure=match["figure"], page=match["page"], reading=item.reading,
                                  precision="exact" if exact else "estimated"))
    return out


def cap_severity(finding: Finding) -> str:
    """그림만 근거인 지적, 눈대중 수치에 기댄 수치 불일치는 '확인 필요'를 넘지 않는다."""
    if not finding.figure_evidence:
        return finding.severity
    if not finding.evidence:
        return "verify"
    guessed = any(e.precision == "estimated" and numbers(e.reading) for e in finding.figure_evidence)
    sure = any(e.precision == "exact" for e in finding.figure_evidence)
    numeric = finding.category in NUMERIC or MISMATCH.search(f"{finding.title} {finding.claim}")
    return "verify" if numeric and guessed and not sure else finding.severity


def shown_numbers(findings) -> str:
    """그림에 글자로 적혀 있던 근거. 수정 예시의 수치를 확인할 때 원고에 있는 값처럼 본다."""
    return " ".join(e.reading for f in findings for e in f.figure_evidence if e.precision == "exact")


def notes(saved: dict) -> list[str]:
    """보고서의 '확인하지 못한 것'. 본 쪽, 상한 때문에 못 본 쪽, 읽지 못한 부분을 나눠 적는다."""
    found = FigurePages.model_validate(saved["found"])
    pages = lambda rows: ", ".join(map(str, sorted(set(rows)))) + "쪽"  # noqa: E731
    out = []
    if saved["status"] == "failed":
        out.append("그림 읽기에 실패해 " + (f"{pages(found.numbers)}의 " if found.numbers else "") + "그림은 보지 못했습니다.")
    elif saved["status"] == "none":
        out.append("이미지로 볼 그림을 찾지 못했습니다. 그림이 있다면 직접 확인해 주세요.")
    else:
        checked = saved["checked"]
        seen = [r["page"] for r in checked["figures"]]
        if seen:
            out.append(f"{pages(seen)}의 그림을 이미지로 읽었습니다. 읽은 값은 원본 그림과 대조해 주세요.")
        if checked["unread_pages"]:
            out.append(f"{pages(checked['unread_pages'])}은 이미지를 보냈지만 읽은 결과가 없습니다.")
        for r in checked["figures"]:
            if r["unreadable"]:
                name = f"그림 {r['figure']}" if r["figure"] else "그림"
                out.append(f"{r['page']}쪽 {name}에서 읽지 못한 부분: {'; '.join(r['unreadable'])[:200]}")
        for d in checked["needs_check"]:
            out.append(f"{d['page']}쪽 그림과 원고가 어긋날 수 있으나 확인하지 못했습니다: {d['detail']['explanation'][:200]}")
    if found.dropped:
        out.append(f"그림이 많아 {pages([p.page for p in found.dropped])}의 그림은 보지 않았습니다.")
    if found.caption_only:
        out.append(f"{pages(found.caption_only)}에는 그림 설명이 있지만 그림을 찾지 못해 보지 않았습니다.")
    if found.failed:
        out.append(f"{pages(found.failed)}은 그림이 있는지 검사하다 실패해 보지 않았습니다.")
    return out
