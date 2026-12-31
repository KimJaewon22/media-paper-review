"""그림이 있는 쪽을 LLM 없이 찾아 이미지로 만든다. 캡션, 삽입 이미지, 벡터 도형을 함께 본다."""
import hashlib
import io
import logging
import re
import threading
import unicodedata
from collections import Counter
from pathlib import Path

import pdfplumber
import pypdfium2 as pdfium
from pydantic import BaseModel, Field

logging.getLogger("pdfminer").setLevel(logging.ERROR)

# PDFium은 스레드에 안전하지 않다. 앱 전체가 이 잠금 하나를 함께 써야 한다.
PDFIUM_LOCK = threading.Lock()

MAX_FIGURE_PAGES = 6
# A4와 레터 한 쪽이 Claude 고해상도 한도(긴 변 2576px, 4784토큰) 안에 들어 다시 줄지 않는 크기.
FIGURE_SCALE, FIGURE_MAX_SIDE, FIGURE_MAX_BYTES = 3.0, 2150, 3_500_000

IMAGE_AREA, CAPTIONED_IMAGE_AREA = 0.03, 0.01   # 쪽 넓이에 대한 비율
VECTOR_AREA, CAPTIONED_VECTOR_AREA = 0.05, 0.01
VECTOR_MARKS, CAPTIONED_VECTOR_MARKS = 20, 2
VECTOR_SIDE = 60    # 캡션 없는 도형 묶음의 짧은 변(pt). 가로로 긴 로고와 뱃지를 거른다
REPEATED = 3        # 같은 그림이 이만큼의 쪽에 같은 자리로 나오면 장식이다. 도형은 전체 쪽의 1/3도 넘어야 한다
CELL = 20           # 도형을 묶는 격자(pt)

_NUMBER = r"(?:[A-Z]{1,3}[-.]?)?\d{1,3}(?:[-.–]\d{1,3})*[a-z]?"
_KOREAN = re.compile(rf"^(?P<open>[\[<〈《【(]\s*)?그림\s*(?P<label>{_NUMBER})(?P<close>\s*[\]>〉》】)])?(?P<rest>.*)$")
_ENGLISH = re.compile(rf"^(?P<open>[\[<〈]\s*)?(?:figure|fig\.?)\s*(?P<label>{_NUMBER})(?P<close>\s*[\]>〉])?(?P<rest>.*)$", re.I)
_PARTICLE = re.compile(r"^(?:의|은|는|이|가|을|를|도|만|및|[과와](?:의|는|도|같이|같은)?|에(?:는|도|서|서는|서도|서의|서와|서처럼|게)?"
                       r"|(?:으)?로(?:는|도|부터|써)?|처럼|까지|부터|보다|이다|이며|이고|참조|참고|같이)"
                       r"(?=[\s,.)]|$)")
_LEAD_IN = re.compile(r"(?:[,(–-]|\b(?:in|see|and|or|to|of|by|from|with|the|as|that|on|than|also|cf\.|e\.g\.,?))$", re.I)
_LEADERS = re.compile(r"(?:\.\s?){4,}|…{2,}|·{4,}")


class FigurePage(BaseModel):
    page: int
    labels: list[str] = Field(default_factory=list)    # 캡션에서 읽은 번호. 비면 캡션 없이 찾은 쪽
    signals: list[str] = Field(default_factory=list)   # caption | image | vector
    area: float = 0.0                                  # 가장 큰 그림 후보가 쪽에서 차지하는 비율


class FigurePages(BaseModel):
    pages: list[FigurePage] = Field(default_factory=list)      # 이미지로 볼 쪽. 쪽 번호 순서
    dropped: list[FigurePage] = Field(default_factory=list)    # 상한 때문에 못 보는 쪽
    caption_only: list[int] = Field(default_factory=list)      # 캡션은 있으나 그림 자체를 찾지 못한 쪽
    failed: list[int] = Field(default_factory=list)            # 검사하다 실패한 쪽

    @property
    def numbers(self) -> list[int]:
        return [p.page for p in self.pages]


def _clean(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text.replace("\0", " ")).split())


def caption_label(line: str, previous: str = "") -> str:
    """캡션으로 시작하는 줄이면 그림 번호, 본문 언급이면 빈 문자열. previous는 같은 단의 바로 윗줄이다."""
    line, previous = _clean(line), _clean(previous)
    if _LEADERS.search(line):  # 그림 목차
        return ""
    found = _KOREAN.match(line)
    if found:
        rest = found["rest"]
        if bool(found["open"]) != bool(found["close"]) or _PARTICLE.match(rest.lstrip()) or rest.startswith((",", ")", ";")):
            return ""
        if (found["open"] or "").strip() == "(" and rest.startswith("."):
            return ""
        return found["label"]
    found = _ENGLISH.match(line)
    if not found or bool(found["open"]) != bool(found["close"]) or _LEAD_IN.search(previous):
        return ""
    rest = found["rest"].strip()
    if _PARTICLE.match(rest):  # 〈Fig. 1〉에 제시하였다
        return ""
    if not rest or rest[0] in ".:|–—-" or rest[0] in "\"'“‘" or rest[0].isupper() or "가" <= rest[0] <= "힣":
        return found["label"]
    return ""


def _lines(page) -> list[tuple[str, str]]:
    """(줄, 같은 단의 바로 윗줄). 2단 편집에서 옆 단의 글이 한 줄로 붙지 않게 넓은 빈칸에서 나눈다."""
    rows: list[list[dict]] = []
    for w in sorted(page.extract_words(), key=lambda w: (w["top"] + w["bottom"]) / 2):
        middle = (w["top"] + w["bottom"]) / 2
        if rows and abs(middle - (rows[-1][0]["top"] + rows[-1][0]["bottom"]) / 2) <= 3:
            rows[-1].append(w)
        else:
            rows.append([w])
    parts = []
    for row in rows:
        row.sort(key=lambda w: w["x0"])
        part = [row[0]]
        for w in row[1:]:
            if w["x0"] - part[-1]["x1"] > max(9, w["bottom"] - w["top"]):
                parts.append(part)
                part = []
            part.append(w)
        parts.append(part)
    out = []
    for i, part in enumerate(parts):
        x0, top, height = part[0]["x0"], part[0]["top"], part[0]["bottom"] - part[0]["top"]
        above = next((q for q in reversed(parts[:i]) if q[0]["x0"] - 15 <= x0 <= q[-1]["x1"]
                      and 0 < top - q[0]["top"] <= 2.2 * height), None)
        out.append((" ".join(w["text"] for w in part), " ".join(w["text"] for w in above) if above else ""))
    return out


def _box(o, page) -> tuple[float, float, float, float]:
    x0, top, x1, bottom = page.bbox
    return max(o["x0"], x0), max(o["top"], top), min(o["x1"], x1), min(o["bottom"], bottom)


def _share(box, page) -> float:
    return max(box[2] - box[0], 0) * max(box[3] - box[1], 0) / max(page.width * page.height, 1)


def _spot(o) -> tuple:
    """되풀이되는 장식을 알아볼 열쇠. 크기와 자리가 같아도 내용이 다른 이미지는 다른 그림이다."""
    content = ""
    if o["object_type"] == "image":
        stream = o["stream"]
        content = hashlib.sha256(stream.rawdata or stream.data or b"").hexdigest()
    return o["object_type"], content, *(round(o[k]) for k in ("x0", "top", "x1", "bottom"))


def _repeated(pages: list) -> tuple[set, list[int]]:
    """(여러 쪽에 되풀이되는 장식, 읽지 못한 쪽)."""
    count, failed = Counter(), []
    for page in pages:
        try:
            count.update({_spot(o) for o in page.images + page.curves + page.lines + page.rects})
        except Exception:  # noqa: BLE001 - 깨진 쪽 하나 때문에 나머지를 포기하지 않는다
            failed.append(page.page_number)
    common = max(REPEATED, len(pages) // 3)  # 같은 틀에 그린 그래프는 축과 테두리가 겹친다
    return {spot for spot, n in count.items() if n >= (REPEATED if spot[0] == "image" else common)}, failed


def _table_boxes(page) -> list[tuple]:
    """칸이 절반 이상 찬 2×2 이상만 표로 본다. 격자선이 있는 그래프와 상자 그림은 칸이 비어 있다."""
    boxes = []
    for table in page.find_tables():
        cells = [c for row in table.extract() for c in row]
        filled = sum(bool((c or "").strip()) for c in cells)
        rows = len(table.rows)
        if rows >= 2 and len(cells) >= 2 * rows and filled * 2 >= len(cells):
            boxes.append(table.bbox)
    return boxes


def _inside(box, outer, slack=3) -> bool:
    return (box[0] >= outer[0] - slack and box[1] >= outer[1] - slack
            and box[2] <= outer[2] + slack and box[3] <= outer[3] + slack)


def _clusters(marks: list[tuple[bool, tuple]]) -> list[tuple[int, tuple]]:
    """(세는 도형의 수, 묶음 전체의 영역). 격자에서 맞닿은 칸끼리 한 묶음이다."""
    cells: dict[tuple[int, int], list[int]] = {}
    for i, (_, (x0, top, x1, bottom)) in enumerate(marks):
        for cx in range(int(x0 // CELL), int(x1 // CELL) + 1):
            for cy in range(int(top // CELL), int(bottom // CELL) + 1):
                cells.setdefault((cx, cy), []).append(i)
    out, seen = [], set()
    for start in cells:
        if start in seen:
            continue
        seen.add(start)
        stack, members = [start], set()
        while stack:
            cx, cy = stack.pop()
            members.update(cells[cx, cy])
            for near in ((cx + dx, cy + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)):
                if near in cells and near not in seen:
                    seen.add(near)
                    stack.append(near)
        group = [marks[i][1] for i in members]
        out.append((sum(marks[i][0] for i in members), (min(b[0] for b in group), min(b[1] for b in group),
                                 max(b[2] for b in group), max(b[3] for b in group))))
    return out


def _marks(page, repeated: set, captioned: bool) -> list[tuple[bool, tuple]]:
    """(수에 넣는지, 영역). 표 안의 선, 쪽을 가로지르는 줄, 여러 쪽에 되풀이되는 장식은 뺀다.
    가로세로 선은 축이나 연결선일 수 있어 묶음의 크기에는 넣되, 캡션이 없으면 수로는 세지 않는다."""
    kept = []
    for o in page.curves + page.lines + page.rects:
        box = _box(o, page)
        width, height = box[2] - box[0], box[3] - box[1]
        # 캡션이 있는 쪽의 본문 자리에서는 반복을 따지지 않는다. 같은 틀의 차트는 축이 쪽마다 같다
        in_body = captioned and 0.08 < box[1] / page.height < 0.92
        if width < 0 or height < 0 or (_spot(o) in repeated and not in_body) or _share(box, page) > 0.85:
            continue
        kind = o["object_type"]
        straight = min(width, height) <= (1.5 if kind == "line" else 3) and kind != "curve"
        long_rule = straight and max(width / page.width, height / page.height) > 0.5
        # 캡션이 있는 쪽의 긴 선은 그래프의 축일 수 있다. 머리글과 바닥글 자리의 줄만 뺀다
        if not long_rule or in_body:
            kept.append((kind, not straight or captioned, box))
    if not kept:
        return []
    tables = _table_boxes(page)
    kept = [k for k in kept if not any(_inside(k[2], t) for t in tables)]
    if not captioned and any(k[0] == "rect" for k in kept):  # 글이 든 칸은 음영을 넣은 표나 글상자다
        middles = [((w["x0"] + w["x1"]) / 2, (w["top"] + w["bottom"]) / 2) for w in page.extract_words()]
        kept = [(kind, counted, b) for kind, counted, b in kept if kind != "rect"
                or not any(b[0] <= x <= b[2] and b[1] <= y <= b[3] for x, y in middles)]
    return [(counted, box) for _, counted, box in kept]


def _inspect(page, repeated: set) -> tuple[FigurePage | None, bool]:
    """(그림이 있는 쪽 또는 None, 캡션만 있는지)."""
    labels = list(dict.fromkeys(filter(None, (caption_label(*pair) for pair in _lines(page)))))
    images = [_share(_box(o, page), page) for o in page.images if _spot(o) not in repeated]
    # 글자층이 있는 쪽을 통째로 덮는 이미지는 스캔한 종이다. 캡션이 있을 때만 그림으로 본다.
    scanned = any(a > 0.85 for a in images) and len(page.chars) > 200
    image = min(sum(images), 1.0)  # 한 그림이 여러 띠로 잘려 들어가기도 한다
    signals, area = ["caption"] if labels else [], 0.0
    if image >= (CAPTIONED_IMAGE_AREA if labels else IMAGE_AREA) and (labels or not scanned):
        signals.append("image")
        area = image
    least, share, side = ((CAPTIONED_VECTOR_MARKS, CAPTIONED_VECTOR_AREA, 0) if labels
                          else (VECTOR_MARKS, VECTOR_AREA, VECTOR_SIDE))
    groups = [_share(box, page) for count, box in _clusters(_marks(page, repeated, bool(labels)))
              if count >= least and _share(box, page) >= share and min(box[2] - box[0], box[3] - box[1]) >= side]
    if groups:
        signals.append("vector")
        area = max(area, *groups)
    if "image" not in signals and "vector" not in signals:
        return None, bool(labels)
    return FigurePage(page=page.page_number, labels=labels, signals=signals, area=round(area, 3)), False


def find_figures(path: Path, limit: int = MAX_FIGURE_PAGES) -> FigurePages:
    """그림이 있는 쪽. 상한을 넘으면 캡션이 있는 쪽을 앞에서부터, 그다음 큰 그림부터 고른다."""
    found, out = [], FigurePages()
    with pdfplumber.open(path) as pdf:
        repeated, out.failed = _repeated(pdf.pages)
        for page in pdf.pages:
            if page.page_number in out.failed:
                continue
            try:
                figure, caption_only = _inspect(page, repeated)
            except Exception:  # noqa: BLE001
                out.failed.append(page.page_number)
                continue
            finally:
                page.close()
            if figure:
                found.append(figure)
            elif caption_only:
                out.caption_only.append(page.page_number)
    ranked = sorted(found, key=lambda f: (0, f.page) if f.labels else (1, -f.area, f.page))
    out.pages = sorted(ranked[:limit], key=lambda f: f.page)
    out.dropped = sorted(ranked[limit:], key=lambda f: f.page)
    out.failed.sort()
    return out


def render_page(path: Path, number: int, *, scale: float = 1.6, max_side: int = 2400,
                max_bytes: int | None = None) -> bytes:
    """한 쪽 전체의 PNG. 없는 쪽이면 IndexError. max_bytes를 넘으면 들어갈 때까지 줄인다."""
    with PDFIUM_LOCK:
        document = pdfium.PdfDocument(path)
        try:
            if not 1 <= number <= len(document):
                raise IndexError(number)
            page = document[number - 1]
            try:
                width, height = page.get_size()
                scale = min(scale, max_side / max(width, height, 1))
                while True:
                    bitmap = page.render(scale=scale)
                    out = io.BytesIO()
                    bitmap.to_pil().save(out, "PNG")
                    bitmap.close()
                    if max_bytes is None or out.tell() <= max_bytes or scale * max(width, height) < 400:
                        return out.getvalue()
                    scale *= 0.8
            finally:
                page.close()
        finally:
            document.close()


def render_figure_page(path: Path, number: int) -> bytes:
    """그림 읽기 호출에 보낼 해상도. 축 글자가 읽히는 크기다."""
    return render_page(path, number, scale=FIGURE_SCALE, max_side=FIGURE_MAX_SIDE, max_bytes=FIGURE_MAX_BYTES)
