"""저자가 밝힌 한계를 다루는 결정적 규칙. LLM의 판정은 인용문이 확인될 때만 받아들인다."""
from ..checks.quotes import locate_quote, squash
from ..ingest.limitations import is_limitation_sentence
from ..ingest.model import Item, Manuscript
from ..ingest.sections import detect_sections, heading_names, page_section_map
from .finalize import NUMBER, _numbers

MAX_SOLVABLE = 4
CLAIM_SECTIONS = {"abstract", "discussion", "conclusion"}


def find_limitation(quote: str | None, m: Manuscript) -> Item | None:
    """인용문이 저자가 밝힌 한계 문장인지 확인한다. 추출기가 놓친 문장은 원고에 있고 한계를 말하는 문장일 때만 받는다."""
    key = squash(quote)
    if len(key) < 12:
        return None
    for item in m.limitations:
        if key in squash(item.text) or (len(squash(item.text)) >= 25 and squash(item.text) in key):
            return item
    page = locate_quote(quote, m.pages)
    return Item(id="", page=page, text=quote) if page and is_limitation_sentence(quote) else None


def _sections_at(quote: str, page: int, m: Manuscript) -> set[str]:
    """인용문 바로 앞의 절 제목. 첫 제목 앞(표제와 초록)은 abstract로 본다."""
    names, text, marks = {"abstract"}, "", []
    for n in sorted(m.pages):
        if n > page + 1:
            break
        for line in m.pages[n].splitlines():
            found = heading_names(line)
            if found:
                names = found
            marks.append((len(text), n, names))
            text += squash(line)
    start = next((i for i, n, _ in marks if n == page), 0)
    at = text.find(squash(quote), start)
    last = [names for i, _, names in marks if i <= at][-1:]
    # 쪽 단위로 본 절도 함께 본다. 줄 단위 제목은 본문 줄바꿈 때문에 틀릴 때가 있다.
    return set().union(*last, {page_section_map(detect_sections(m.pages)).get(page, "")})


def find_overclaim(quote: str | None, page: int | None, m: Manuscript) -> int | None:
    """초록, 논의, 결론에 실제로 있는 단정 문장이면 그 쪽."""
    if not quote or find_limitation(quote, m):
        return None
    found = locate_quote(quote, m.pages, page)
    return found if found and _sections_at(quote, found, m) & CLAIM_SECTIONS else None


def check_limitation(v: dict, m: Manuscript) -> dict:
    """판정의 limitation을 repeats | contradicts | none으로 확정하고 확인된 쪽을 붙인다."""
    kind = v.get("limitation", "none")
    item = find_limitation(v.get("limitation_quote"), m) if kind != "none" else None
    if item is None:
        return v | {"limitation": "none", "limitation_page": None}
    over = find_overclaim(v.get("overclaim_quote"), v.get("overclaim_page"), m) if kind == "contradicts" else None
    # 결론이 한계를 넘었다는 문장을 찾지 못하면 남는 것은 한계의 되풀이뿐이다
    return v | {"limitation": "contradicts" if over else "repeats", "limitation_page": item.page, "overclaim_page": over}


def mask_numbers(text: str, m: Manuscript) -> str:
    """원고에 없는 수치를 [  ]로 비운다."""
    known = _numbers(" ".join(m.pages.values()))
    return NUMBER.sub(lambda n: n[0] if _numbers(n[0]) <= known else "[  ]", text or "")


def solvable_limitations(rows: list[dict], m: Manuscript) -> list[dict]:
    """글 수정·재분석(now)이나 작은 추가 자료(small_data)로 풀리는 것만 최대 4개."""
    out, seen = [], set()
    for row in sorted((r for r in rows if r["kind"] != "new_study"), key=lambda r: r["kind"] != "now"):
        item = find_limitation(row["quote"], m) or next((i for i in m.limitations if i.id == row["id"] and row["id"] and not row["quote"]), None)
        if item is None or squash(item.text) in seen or not row["method"]:
            continue
        seen.add(squash(item.text))
        basis = []
        for e in row["basis"]:
            page = None if find_limitation(e["quote"], m) else locate_quote(e["quote"], m.pages, e["page"])
            if page:
                basis.append({"page": page, "quote": e["quote"]})
        out.append({"kind": row["kind"], "limitation": item.text, "page": item.page, "basis": basis,
                    "basis_note": row["basis_note"],
                    "conditional": row["kind"] == "small_data" or not (basis and row["data_confirmed"]),
                    "partial": row["partial"] or bool(row["remaining"]), "remaining": row["remaining"],
                    "external_data": row["external_data"],
                    "method": row["method"], "effort": row["effort"],
                    "example_text": mask_numbers(row["example_text"], m)})
    return out[:MAX_SOLVABLE]


def contradiction_claim(v: dict) -> str:
    return v.get("corrected_claim") or (f"{v['limitation_page']}쪽에서 한계로 밝힌 내용을 {v['overclaim_page']}쪽에서는 "
                                        "한계가 없는 것처럼 단정합니다. 두 문장이 서로 어긋납니다.")
