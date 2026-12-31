"""한글 저자-연도 표기. 가운뎃점으로 이은 공동 저자, 긴 기관명, 띄어 쓴 이름, 줄바꿈으로 갈라진 이름을 읽는다."""
import re
from dataclasses import dataclass

HANGUL = "가-힣"
DOTS = "·․・ㆍ‧･∙⋅"
_YEAR = r"(?:19|20)\d{2}[a-z]?"
_WRAP = "\x01"  # 낱말 중간일 수도 있는 줄바꿈
_NAME = rf"(?:(?:[{HANGUL}]+{_WRAP})?[{HANGUL}]{{2,20}}|[{HANGUL}]+{_WRAP}[{HANGUL}]|(?<![{HANGUL}{_WRAP}])[{HANGUL}]\s[{HANGUL}](?![{HANGUL}]))"
_GROUP = rf"(?<![{HANGUL}{_WRAP}]){_NAME}(?:\s*[{DOTS}&]\s*{_NAME})*(?:\s*외(?:\s*\d+\s*[인명])?|\s+등)?"
_YEARS = rf"{_YEAR}(?:\s*,\s*{_YEAR})*(?![\d년월.-])"
_NARRATIVE = re.compile(rf"(?P<names>{_GROUP})\s*\(\s*(?P<years>{_YEARS})\s*[),:;]")
_PAREN = re.compile(r"\(([^()]{1,240})\)")
_IN_PAREN = re.compile(rf"(?P<names>{_GROUP})\s*,?\s*(?P<years>{_YEARS})")
_NOT_NAMES = {"기준", "이하", "이상", "현재", "경우", "시행", "개정"}

# 항목 첫머리. 기관명은 띄어 쓸 수 있지만 바로 뒤에 (연도가 있어야 한다.
_ENTRY_NAME = rf"[{HANGUL}]+(?:\s[{HANGUL}]+){{0,3}}"
_ENTRY = rf"{_ENTRY_NAME}(?:\s*[{DOTS}&,]\s*{_ENTRY_NAME})*(?:\s*외(?:\s*\d+\s*[인명])?)?\s*\.?\s*\(\s*{_YEAR}"
ENTRY_START = re.compile("^" + _ENTRY)
ENTRY_BREAK = re.compile(rf"(?<![{HANGUL}{DOTS},&\s])\s+(?={_ENTRY})")


@dataclass(frozen=True)
class Citation:
    label: str                            # 보고서에 보일 저자
    names: tuple[tuple[str, ...], ...]    # 이름마다 가능한 표기
    year: str


def _bare(text: str) -> str:
    return re.sub(rf"[^{HANGUL}A-Za-z]", "", text)


def _variants(raw: str) -> tuple[str, ...]:
    """줄바꿈 앞 조각은 앞 낱말일 수도, 같은 이름의 일부일 수도 있다."""
    joined = _bare(raw)
    after = _bare(raw.split(_WRAP)[-1])
    # 줄 첫머리가 세 글자면 온전한 사람 이름일 때가 많다. 표시는 첫 번째 표기로 한다.
    order = (after, joined) if len(after) == 3 else (joined, after)
    return tuple(dict.fromkeys(v for v in order if len(v) >= 2))


def _citation(names: str, year: str) -> Citation | None:
    others = bool(re.search(r"(?:외(?:\s*\d+\s*[인명])?|\s등)$", names)) and not re.fullmatch(rf"[{HANGUL}]{{2,3}}", names)
    core = re.sub(r"\s*외(?:\s*\d+\s*[인명])?$|\s+등$", "", names) if others else names
    parts = tuple(v for v in (_variants(p) for p in re.split(f"[{DOTS}&]", core)) if v)
    if not parts or parts[-1][0] in _NOT_NAMES:
        return None
    return Citation("·".join(p[0] for p in parts) + (" 외" if others else ""), parts, year.casefold())


def citations(text: str) -> list[Citation]:
    text = re.sub(rf"(?<=[{HANGUL}])[ \t]*\n[ \t]*(?=[{HANGUL}])", _WRAP, text)
    text = re.sub(r"\s*\n\s*", " ", text)
    found = [(m["names"], m["years"]) for m in _NARRATIVE.finditer(text)]
    for paren in _PAREN.finditer(text):
        found += [(m["names"], m["years"]) for m in _IN_PAREN.finditer(paren[1])]
    out = {}
    for names, years in found:
        for year in re.findall(_YEAR, years):
            c = _citation(names, year)
            if c:
                out.setdefault((c.names, c.year), c)
    return list(out.values())


def _head(entry: str) -> str:
    """연도 앞의 저자 부분."""
    return re.split(_YEAR, entry, maxsplit=1)[0]


def first_author(entry: str) -> str:
    return _bare(re.split(rf"[{DOTS}&,(.]|\s외", entry, maxsplit=1)[0])


def _entry_years(entry: str) -> set[str]:
    """머리의 (연도)만 본다. 제목 속 연도는 쓰지 않는다."""
    m = re.search(_YEAR, entry)
    return {m[0].casefold()[:4]} if m else set()


def _names_in(c: Citation, text: str) -> bool:
    text = _bare(text)
    return all(any(v in text for v in variants) for variants in c.names)


def lookup(c: Citation, entries: list[str]) -> str:
    """listed | year_mismatch | missing. 공동 저자를 모두 적은 인용은 이름이 모두 한 항목에 있어야 한다."""
    if any(_names_in(c, _head(e)) and c.year[:4] in _entry_years(e) for e in entries):
        return "listed"
    # 저자 대신 자료 이름으로 인용한 경우(예: 가계동향조사(2018)). 같은 항목에 이름과 연도가 있으면 있는 것으로 본다.
    if any(_names_in(c, e) and c.year[:4] in _entry_years(e) for e in entries):
        return "listed"
    return "year_mismatch" if any(_names_in(c, _head(e)) for e in entries) else "missing"


def is_cited(entry: str, found: list[Citation]) -> bool:
    return any(lookup(c, [entry]) == "listed" for c in found)
