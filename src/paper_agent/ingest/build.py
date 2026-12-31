"""PDF 또는 페이지 목록에서 Manuscript를 만든다. LLM과 네트워크를 쓰지 않는다."""
import hashlib
import json
import re
from pathlib import Path

from ..checks.coder_reliability import check_coder_reliability
from ..checks.refcheck import _author_year_pairs, _reference_entries, _reference_section, check_references
from ..checks.statcheck import check_statistics
from .limitations import extract_limitations
from .model import Item, Manuscript
from .pdf import read_pdf
from .sections import detect_sections

_HYP = re.compile(r"(?:^|(?<=[\s(]))((?:H|RQ)\s?\d{1,2}[a-e]?|연구\s*(?:문제|질문|가설)\s*\d{1,2}|가설\s*\d{1,2})\s*[:.)]\s*(?=(.{15,400}))", re.I)


def extract_hypotheses(pages: dict[int, str]) -> list[Item]:
    out = {}
    for n, text in sorted(pages.items()):
        flat = " ".join(text.split())
        for m in _HYP.finditer(flat):
            label = re.sub(r"\s+", "", m.group(1)).upper()
            sentence = re.split(r"(?<=[.?!])\s", m.group(2))[0]
            out.setdefault(label, Item(id=label, page=n, text=sentence[:300],
                                       kind="question" if "RQ" in label or "문제" in label or "질문" in label else "hypothesis"))
    return list(out.values())


def _renumber(rows: list[dict], prefix: str) -> list[dict]:
    return [{**r, "id": f"{prefix}{i}"} for i, r in enumerate(rows, 1)]


def from_pages(pages, *, parser="pages", tables=(), hidden=(), warnings=(), source_hash="") -> Manuscript:
    if isinstance(pages, list):
        pages = {i: t for i, t in enumerate(pages, 1)}
    ref_pages = _reference_section(pages, None) or []
    entries = _reference_entries(pages, ref_pages) if ref_pages else []
    where = {}
    for n in ref_pages:
        flat = " ".join(pages[n].split())
        for i, (_, _, entry) in enumerate(entries):
            if i not in where and entry[:40] in flat:
                where[i] = n
    citations = {}
    for n, text in sorted(pages.items()):
        if n not in ref_pages:
            for author, year in _author_year_pairs(text):
                citations.setdefault((author, year), n)
    body = {n: t for n, t in pages.items() if n not in ref_pages}
    return Manuscript(
        source_hash=source_hash or hashlib.sha256(json.dumps(pages, ensure_ascii=False).encode()).hexdigest(),
        parser=parser, pages=pages, sections=[s.as_dict() for s in detect_sections(pages)], tables=list(tables),
        hypotheses=extract_hypotheses(body), limitations=extract_limitations(pages),
        statistics=_renumber(check_statistics(pages), "S"), reference_issues=_renumber(check_references(pages), "R"),
        coder_issues=check_coder_reliability(pages),
        references=[Item(id=f"REF{i + 1}", page=where.get(i, ref_pages[0]), text=e[:600]) for i, (_, _, e) in enumerate(entries)],
        citations=[Item(id=f"CIT{i}", page=n, text=f"{a} ({y})") for i, ((a, y), n) in enumerate(citations.items(), 1)],
        hidden=list(hidden), warnings=list(warnings))


def from_pdf(path: Path) -> Manuscript:
    pages, tables, hidden, warnings = read_pdf(path)
    return from_pages(pages, parser="pypdf+pdfplumber", tables=tables, hidden=hidden, warnings=warnings,
                      source_hash=hashlib.sha256(Path(path).read_bytes()).hexdigest())
