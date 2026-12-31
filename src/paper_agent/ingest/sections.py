"""Deterministic (no-LLM, no network) section and structural-marker detection.

Heading detection is a plain keyword/regex heuristic over short lines, not a
model call, so this module is safe to run on unpublished manuscripts before
any LLM sees the text and never sends anything anywhere.
"""

import re
import unicodedata
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

SECTION_KEYWORDS: dict[str, list[str]] = {
    "abstract": [r"abstract", r"국문\s*초록", r"\b초록\b"],
    "introduction": [r"\bintroduction\b", r"\b서\s*론\b", r"연구의\s*배경"],
    "literature_review": [
        r"literature\s+review", r"related\s+work",
        r"선행\s*연구", r"기존\s*연구",
    ],
    "theory": [
        r"theoretical\s+(?:framework|background)",
        r"이론적\s*(?:배경|논의|틀)",
    ],
    "method": [
        r"method(?:s|ology)?\b", r"data\s+and\s+method",
        r"연구\s*방법", r"연구\s*설계", r"\b방법\b",
    ],
    "results": [
        r"\bresults?\b", r"\bfindings?\b",
        r"연구\s*결과", r"분석\s*결과", r"\b결과\b",
    ],
    "discussion": [r"\bdiscussion\b", r"\b논\s*의\b"],
    "conclusion": [r"\bconclusion", r"결\s*론", r"요약\s*및\s*결론"],
    "appendix": [r"\bappendix\b", r"부\s*록"],
    "references": [r"\breferences\b", r"bibliography", r"참고\s*문헌"],
}

_HEADING_PATTERNS = {
    name: [re.compile(pattern, re.I) for pattern in patterns]
    for name, patterns in SECTION_KEYWORDS.items()
}

_LEADING_NUMBER = re.compile(r"^([ⅠⅡⅢⅣⅤⅥⅦⅧ0-9]{1,3}[.\)、]|[0-9]+\.[0-9]+)\s*")

MARKER_PATTERNS = {
    "table": re.compile(r"(?:Table|표)\s*\d+", re.I),
    "figure": re.compile(r"(?:Figure|Fig\.|그림)\s*\d+", re.I),
    "research_question": re.compile(
        r"\bRQ\s*\d+\b|연구\s*문제\s*\d+|연구\s*질문\s*\d+", re.I
    ),
    "hypothesis": re.compile(r"\bH\d{1,2}\b|가설\s*\d+", re.I),
}


@dataclass
class SectionSpan:
    name: str
    start_page: int
    end_page: int

    def as_dict(self) -> dict[str, object]:
        return {
            "name": self.name,
            "start_page": self.start_page,
            "end_page": self.end_page,
        }


@dataclass
class StructureMarker:
    kind: str
    label: str
    page: int

    def as_dict(self) -> dict[str, object]:
        return {"kind": self.kind, "label": self.label, "page": self.page}


def _heading_section(line: str) -> str:
    return next(iter(heading_names(line)), "")


def heading_names(line: str) -> dict[str, None]:
    """제목 줄이 가리키는 절 이름들. '결과 및 논의'처럼 둘 이상일 수 있다. 제목이 아니면 비어 있다."""
    stripped = " ".join(line.strip().split())
    if not stripped or len(stripped) > 60:
        return {}
    if "|" in stripped:
        return {}  # link rows such as "PubMed Abstract | Publisher Full Text"
    body = _LEADING_NUMBER.sub("", stripped)
    words = body.split()
    # A heading is a short, capitalised label; a title or sentence fragment
    # that merely contains "findings" or "results" is not one.
    if len(words) > 6 or (len(words) > 3 and body[:1].islower()):
        return {}
    return {name: None for name, patterns in _HEADING_PATTERNS.items() if any(p.search(body) for p in patterns)}


# 참고문헌에는 '…소득 결과.｣'나 'PubMed Abstract'처럼 절 이름이 든 줄이 많다. 절 이름만 있는 줄에서만 구역을 끝낸다.
_AFTER_REFERENCES = re.compile(
    r"(?:(?:materials?\s+and\s+)?methods?|introduction|results?|discussion|conclusions?|초록|국문\s*초록|"
    r"(?:abstract|appendix|appendices|부\s*록)(?:\s*[A-Z0-9]{1,2})?(?:\s*[:.].*)?)", re.I)


def _ends_references(line: str) -> bool:
    body = _LEADING_NUMBER.sub("", " ".join(line.split())).strip("[]<>【】() ")
    return bool(_AFTER_REFERENCES.fullmatch(body))


def detect_sections(page_texts: dict[int, str]) -> list[SectionSpan]:
    """Assign each page a canonical section name by scanning for headings.

    A page keeps the most recently seen heading until a new one appears;
    pages before the first recognized heading are "unknown" rather than
    guessed.
    """
    pages = sorted(page_texts)
    current = "unknown"
    spans: list[SectionSpan] = []
    for page in pages:
        for line in page_texts[page].splitlines():
            found = _heading_section(line)
            if found and (current != "references" or found == current or _ends_references(line)):
                current = found
                break
        if spans and spans[-1].name == current:
            spans[-1].end_page = page
        else:
            spans.append(SectionSpan(current, page, page))
    return spans


def line_key(line: str) -> str:
    return re.sub(r"[\s\d\0]+", "", unicodedata.normalize("NFKC", line))


def running_lines(page_texts: dict[int, str]) -> set[str]:
    """세 쪽 이상에서 맨 위나 맨 아래에 되풀이되는 줄(머리글, 바닥글). 쪽 번호는 빼고 비교한다."""
    counts = Counter()
    for text in page_texts.values():
        lines = [x for x in map(line_key, text.splitlines()) if x]
        counts.update(set(lines[:2] + lines[-2:]))
    return {line for line, n in counts.items() if n >= 3}


def page_section_map(spans: Sequence[SectionSpan]) -> dict[int, str]:
    mapping: dict[int, str] = {}
    for span in spans:
        for page in range(span.start_page, span.end_page + 1):
            mapping[page] = span.name
    return mapping


def detect_markers(page_texts: dict[int, str]) -> list[StructureMarker]:
    markers: list[StructureMarker] = []
    seen = set()
    for page in sorted(page_texts):
        text = page_texts[page]
        for kind, pattern in MARKER_PATTERNS.items():
            for match in pattern.finditer(text):
                label = " ".join(match.group(0).split())
                key = (kind, label, page)
                if key not in seen:
                    seen.add(key)
                    markers.append(StructureMarker(kind, label, page))
    return markers
