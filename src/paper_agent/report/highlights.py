"""인용문이 PDF의 어디에 있는지 찾는다. 화면의 강조와 공유본의 형광 표시가 같이 쓴다."""
import re
import unicodedata
from pathlib import Path

import pdfplumber

from ..checks.quotes import squash

ELLIPSIS = re.compile(r"\.{3,}|…|\[\.\.\.\]")


def _key(text: str) -> str:
    # NFKD: 조합형과 완성형 한글이 같은 글자가 되게 한다.
    return unicodedata.normalize("NFKD", squash(text))


def _page_chars(pdf, number: int) -> list[tuple[int, dict, tuple]]:
    """(쪽, 글자, 화면에 그려지는 영역). 영역은 pypdfium2가 그리는 CropBox다."""
    if not 1 <= number <= len(pdf.pages):
        return []
    page = pdf.pages[number - 1]
    box, media = page.cropbox, page.mediabox
    view = (max(box[0], media[0]), max(box[1], media[1]), min(box[2], media[2]), min(box[3], media[3]))
    return [(number, c, view) for c in page.chars
            if c["size"] > 2 and c["x1"] > view[0] and c["x0"] < view[2] and c["bottom"] > view[1] and c["top"] < view[3]
            and not "\ue000" <= c["text"][:1] <= "\uf8ff"]


def _match(chars, quote: str) -> list[int]:
    """인용문에 해당하는 글자 번호. 말줄임표로 나눈 조각이 하나라도 없으면 빈 목록."""
    pieces, owner = [], []
    for index, (_, char, _) in enumerate(chars):
        key = _key(char["text"])
        pieces.append(key)
        owner += [index] * len(key)
    haystack, found, position = "".join(pieces), [], 0
    parts = [p for p in (_key(x) for x in ELLIPSIS.split(quote or "")) if p]
    for part in parts:
        start = haystack.find(part, position)
        if start < 0:
            start = haystack.find(part)
        if start < 0:
            return []
        position = start + len(part)
        found += owner[start:position]
    return sorted(set(found))


def _rects(chars, indexes) -> list[dict]:
    """글자를 줄 단위 사각형으로 묶고 쪽 크기에 대한 비율로 바꾼다."""
    lines = []
    for i in indexes:
        page, c, view = chars[i]
        x0, x1, top, bottom = c["x0"], c["x1"], c["top"], c["bottom"]
        last = lines[-1] if lines else None
        middle = (top + bottom) / 2
        if last and last[0] == page and last[2] <= middle <= last[4] and -c["size"] <= x0 - last[3] <= 3 * c["size"]:
            last[1:5] = [min(last[1], x0), min(last[2], top), max(last[3], x1), max(last[4], bottom)]
        else:
            lines.append([page, x0, top, x1, bottom, view])
    out = []
    for page, x0, top, x1, bottom, (vx0, vtop, vx1, vbottom) in lines:
        width, height = vx1 - vx0, vbottom - vtop
        left, up = max(0.0, (x0 - vx0) / width), max(0.0, (top - vtop) / height)
        out.append({"page": page, "x": round(left, 5), "y": round(up, 5),
                    "w": round(min(1.0, (x1 - vx0) / width) - left, 5),
                    "h": round(min(1.0, (bottom - vtop) / height) - up, 5)})
    return out


def find_highlights(path: Path, evidence: list[dict]) -> list[dict]:
    rects = []
    with pdfplumber.open(path) as pdf:
        for item in evidence:
            number, quote = item.get("page") or 0, item.get("quote") or ""
            first = _page_chars(pdf, number)
            by_line = sorted(first, key=lambda r: (round(r[1]["top"]), r[1]["x0"]))
            # 원래 순서, 줄 순서, 다음 쪽까지 이어 붙인 순서로 찾는다.
            for chars in (first, by_line, None):
                chars = first + _page_chars(pdf, number + 1) if chars is None else chars
                indexes = _match(chars, quote)
                if indexes:
                    rects += _rects(chars, indexes)
                    break
    return rects
