"""PDF에서 페이지별 글자, 표, 숨은 글자를 뽑는다. 파서 선택 이유는 docs/decisions/002-parser.md."""
import logging
import re
from pathlib import Path

import pdfplumber
from pypdf import PdfReader

from .model import HiddenText, Table

logging.getLogger("pypdf").setLevel(logging.ERROR)
logging.getLogger("pdfminer").setLevel(logging.ERROR)

ZERO_WIDTH = re.compile("[\u200b-\u200f\u202a-\u202e\u2060-\u2064\ufeff\U000e0000-\U000e007f]")
# 글꼴 전용 영역 글자는 뜻이 없는 조판 흔적이다. 본문에서 빼되 숨은 글자로 알리지는 않는다.
PRIVATE_USE = re.compile("[\ue000-\uf8ff]")
MAX_BYTES, MAX_PAGES = 60_000_000, 200


class PdfError(ValueError):
    """사용자에게 그대로 보여 줄 수 있는 한국어 오류."""


def _luminance(color) -> float | None:
    """0(검정)~1(흰색). 패턴처럼 모르는 색은 None."""
    if color is None:
        return 0.0
    if isinstance(color, (int, float)):
        color = (color,)
    if not all(isinstance(c, (int, float)) for c in color):
        return None
    if len(color) == 1:
        return float(color[0])
    if len(color) == 3:
        return 0.299 * color[0] + 0.587 * color[1] + 0.114 * color[2]
    if len(color) == 4:
        c, m, y, k = color
        return (1 - k) * (1 - (0.299 * c + 0.587 * m + 0.114 * y))
    return None


def _covered(char, shapes) -> bool:
    x, y = (char["x0"] + char["x1"]) / 2, (char["top"] + char["bottom"]) / 2
    return any(s["x0"] <= x <= s["x1"] and s["top"] <= y <= s["bottom"] for s in shapes)


def hidden_reason(char, page, dark_shapes) -> str:
    if not char["text"].strip(" \t\r\n\0\xa0\u3000") or PRIVATE_USE.match(char["text"]):
        return ""
    if char["size"] <= 2:
        return "아주 작은 글자"
    if char["x1"] < 0 or char["x0"] > page.width or char["bottom"] < 0 or char["top"] > page.height:
        return "페이지 밖 글자"
    lum = _luminance(char.get("non_stroking_color"))
    if lum is not None and lum >= 0.95 and not _covered(char, dark_shapes):
        return "배경과 같은 색"
    return ""


def scan_page(page) -> tuple[list[HiddenText], str | None]:
    """(숨은 글자 목록, 숨은 글자를 뺀 본문). 숨은 글자가 없으면 본문은 None."""
    shapes = [s for s in page.rects + page.curves
              if s.get("fill") and (_luminance(s.get("non_stroking_color")) or 0) < 0.9] + page.images
    found: dict[str, list] = {}
    for char in page.chars:
        reason = hidden_reason(char, page, shapes)
        if reason:
            found.setdefault(reason, []).append(char["text"])
    # 글리프 몇 개는 조판 흔적일 수 있다. 문장이 될 만한 길이만 알린다.
    hidden = [HiddenText(page=page.page_number, reason=r, count=len(c), sample="".join(c)[:80])
              for r, c in found.items() if len(c) >= 8]
    if not hidden:
        return [], None
    clean = page.filter(lambda o: o["object_type"] != "char" or not hidden_reason(o, page, shapes))
    return hidden, clean.extract_text() or ""


def table_markdown(rows) -> str:
    rows = [[re.sub(r"[\s\0]+", " ", c or "").replace("|", "/").strip() for c in r] for r in rows]
    rows = [r for r in rows if any(r)]
    if len(rows) < 2 or max(map(len, rows)) < 2:
        return ""
    lines = ["| " + " | ".join(r) + " |" for r in rows]
    return "\n".join([lines[0], "|" + "---|" * len(rows[0]), *lines[1:]])


def read_pdf(path: Path) -> tuple[dict[int, str], list[Table], list[HiddenText], list[str]]:
    path = Path(path)
    if path.stat().st_size > MAX_BYTES:
        raise PdfError("파일이 60MB를 넘습니다.")
    with path.open("rb") as f:
        if b"%PDF-" not in f.read(1024):
            raise PdfError("PDF 파일이 아닙니다.")
    try:
        reader = PdfReader(path)
        if reader.is_encrypted and not reader.decrypt(""):
            raise PdfError("암호가 걸린 PDF입니다. 암호를 풀고 다시 올려 주세요.")
        if len(reader.pages) > MAX_PAGES:
            raise PdfError(f"{MAX_PAGES}쪽을 넘는 PDF는 다루지 않습니다.")
        pages = {i: p.extract_text() or "" for i, p in enumerate(reader.pages, 1)}
    except PdfError:
        raise
    except Exception as exc:  # 깨진 PDF의 예외 종류가 다양하다
        raise PdfError("PDF를 읽지 못했습니다. 다른 이름으로 다시 저장한 뒤 시도해 주세요.") from exc
    tables, hidden, warnings = [], [], []
    try:
        with pdfplumber.open(path) as pdf:
            for page in pdf.pages:
                n = page.page_number
                bad, clean = scan_page(page)
                if bad:
                    hidden += bad
                    pages[n] = clean
                for rows in page.extract_tables():
                    markdown = table_markdown(rows)
                    if markdown:
                        tables.append(Table(id=f"T{len(tables) + 1}", page=n, markdown=markdown))
    except Exception:  # noqa: BLE001
        warnings.append("표와 숨은 글자 검사를 끝내지 못했습니다. 숨은 글자가 없다고 볼 수 없습니다.")
    for n, text in pages.items():
        zero = ZERO_WIDTH.findall(text)
        if len(zero) >= 8:
            hidden.append(HiddenText(page=n, reason="폭 없는 글자", count=len(zero)))
        # 빈칸을 U+0000으로 적은 글꼴이 있다. 그대로 두면 낱말이 붙고 인용문을 찾지 못한다.
        pages[n] = PRIVATE_USE.sub("", ZERO_WIDTH.sub("", text)).replace("\0", " ")
    empty = sum(len(t.strip()) < 50 for t in pages.values())
    if not pages or sum(map(len, pages.values())) < 500 or empty > len(pages) * 0.6:
        raise PdfError("글자를 읽을 수 없는 스캔 PDF로 보입니다. OCR을 거친 PDF를 올려 주세요.")
    return pages, tables, hidden, warnings
