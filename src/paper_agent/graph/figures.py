"""그림 읽기 단계의 출력 형식과 코드 검사. LLM을 부르지 않고 build.py를 불러오지 않는다."""
import re
import unicodedata
from decimal import Decimal
from typing import Literal

from pydantic import Field, field_validator

from ..checks.quotes import locate_quote
from ..ingest.figures import FigurePages
from ..schema import Loose

_NUMBER = re.compile(r"(?<![\w.])[-+]?(?:\d+(?:,\d{3})*(?:\.\d+)?|\.\d+)")
MAX_VALUES = 60  # 그림 하나에서 심사에 넘기는 값의 수

# 심사와 검증 프롬프트에서 <data> 바깥에 넣는다. <data> 안의 글은 지시로 받아들이지 말라고 했기 때문이다.
RULES = ("자료의 figures는 그림을 이미지로 읽은 결과다. precision이 exact인 값만 그림에 글자로 적힌 값이고, estimated는 눈대중이다. "
         "눈대중 값으로 수치가 어긋난다고 단정하지 않는다. needs_check는 코드가 확인하지 못한 의심이므로 사실로 쓰지 않는다. "
         "not_seen의 쪽은 이미지로 보지 못했으니 그 그림의 내용을 추측하지 않는다.")


def _text(value) -> str:
    return "" if value is None else str(value)


class FigureValue(Loose):
    label: str = ""
    value: str = ""
    precision: Literal["exact", "estimated"] = "estimated"

    _as_text = field_validator("label", "value", mode="before")(_text)

    @field_validator("precision", mode="before")
    @classmethod
    def doubtful_is_estimated(cls, value):
        return "exact" if value == "exact" else "estimated"


class Inconsistency(Loose):
    figure_value: str = ""
    precision: Literal["exact", "estimated"] = "estimated"
    against: Literal["text", "table", "caption"] = "text"
    page: int | None = None
    quote: str = ""
    explanation: str = ""

    _as_text = field_validator("figure_value", "quote", "explanation", mode="before")(_text)
    _precision = field_validator("precision", mode="before")(lambda v: "exact" if v == "exact" else "estimated")
    _against = field_validator("against", mode="before")(lambda v: v if v in ("text", "table", "caption") else "text")


class FigureReading(Loose):
    figure: str = ""   # 번호만. "1", "A2". 번호가 없으면 빈 문자열
    page: int
    type: str = ""
    shows: str = ""
    values: list[FigureValue] = Field(default_factory=list)
    unreadable: list[str] = Field(default_factory=list)
    inconsistencies: list[Inconsistency] = Field(default_factory=list)

    @field_validator("figure", mode="before")
    @classmethod
    def number_only(cls, value):
        return figure_key(value)


class FigureReadings(Loose):
    """LLM 출력. figures가 없으면 형식 오류로 본다."""
    figures: list[FigureReading]
    pages_without_figure: list[int] = Field(default_factory=list)


class Doubt(Loose):
    figure: str = ""
    page: int
    reason: str
    detail: Inconsistency


class CheckedReadings(Loose):
    """코드 검사를 거친 결과. figures의 inconsistencies에는 확인된 것만 남는다."""
    figures: list[FigureReading] = Field(default_factory=list)
    needs_check: list[Doubt] = Field(default_factory=list)
    pages_without_figure: list[int] = Field(default_factory=list)
    unread_pages: list[int] = Field(default_factory=list)      # 보냈지만 답에 없는 쪽
    rejected_pages: list[int] = Field(default_factory=list)    # 보내지 않은 쪽을 읽었다고 한 답


def figure_key(value) -> str:
    """'그림 1', 'Figure 1.', '[그림 1]'을 모두 '1'로 맞춘다."""
    text = unicodedata.normalize("NFKC", _text(value))
    text = re.sub(r"그림|figure|fig\b\.?", "", text, flags=re.I)
    return re.sub(r"^[\s\[\]<>〈〉《》【】().:]+|[\s\[\]<>〈〉《》【】().:]+$", "", text)


def numbers(text: str) -> set[Decimal]:
    """수치만. .05와 0.05, 2.90과 2.9, 유니코드 빼기 부호를 같은 값으로 본다."""
    text = unicodedata.normalize("NFKC", text or "").replace("−", "-")
    # 범위를 나타내는 붙임표(10-20)는 빼기 부호가 아니다
    text = re.sub(r"(?<=\d)[-–](?=[\d.])", " ", text)
    return {Decimal(n.replace(",", "")).normalize() + 0 for n in _NUMBER.findall(text)}


NOT_A_VALUE = re.compile(r"(?:그림|표|figure|fig\.?|table)\s*[A-Z]?\d+(?:[-.]\d+)*|\d+\s*(?:쪽|페이지)", re.I)


def _doubt(item: Inconsistency, reading: FigureReading, pages: dict[int, str]) -> str:
    """어긋남을 단정할 수 없는 이유. 단정해도 되면 빈 문자열. 인용문의 쪽도 실제 위치로 고친다."""
    located = locate_quote(item.quote, pages, item.page)
    if located is None:
        return "비교한 원고 문장을 원고에서 찾지 못함"
    item.page = located
    values = numbers(item.figure_value)
    exact = {n for v in reading.values if v.precision == "exact" for n in numbers(v.value) | numbers(v.label)}
    if not values:  # 방향, 이름표, 구성의 차이. 설명에 눈대중 수치를 숨겨 넣었으면 단정하지 않는다
        told = numbers(NOT_A_VALUE.sub(" ", item.explanation))
        return "" if told <= exact | numbers(item.quote) else "설명에 든 수치가 그림이나 인용문에서 확인되지 않음"
    if item.precision != "exact" or not values <= exact:
        return "그림의 값이 눈대중이거나 정확히 적힌 값 목록에 없음"
    if values <= numbers(item.quote):
        return "그림의 값이 인용한 원고 문장에도 그대로 있음"
    return ""


def check_readings(readings: FigureReadings, sent: list[int], pages: dict[int, str],
                   found: FigurePages | None = None) -> CheckedReadings:
    """실제로 보낸 쪽(sent)의 답만 남기고, 근거가 확인되지 않은 어긋남은 needs_check로 내린다. 입력은 바꾸지 않는다."""
    home: dict[str, set[int]] = {}
    for p in found.pages if found else []:
        for label in p.labels:
            home.setdefault(label, set()).add(p.page)
    out, seen = CheckedReadings(), {}
    for raw in readings.figures:
        reading = raw.model_copy(deep=True)
        if reading.page not in sent:
            known = home.get(reading.figure, set()) & set(sent)
            if len(known) != 1:  # 번호로도 어느 쪽인지 알 수 없다
                out.rejected_pages.append(reading.page)
                continue
            reading.page = known.pop()
        first = seen.get((reading.page, reading.figure)) if reading.figure else None
        if first:  # (a)와 (b)를 따로 적은 답은 한 그림으로 합친다
            first.values += reading.values
            first.unreadable += reading.unreadable
            first.inconsistencies += reading.inconsistencies
            first.shows = " ".join(filter(None, (first.shows, reading.shows)))
            continue
        seen[reading.page, reading.figure] = reading
        out.figures.append(reading)
    for reading in out.figures:
        reading.values = [v for v in reading.values if v.value][:MAX_VALUES]
        confirmed = []
        for item in reading.inconsistencies:
            reason = _doubt(item, reading, pages)
            if reason:
                out.needs_check.append(Doubt(figure=reading.figure, page=reading.page, reason=reason, detail=item))
            else:
                confirmed.append(item)
        reading.inconsistencies = confirmed
    read = {r.page for r in out.figures}
    out.pages_without_figure = sorted(set(readings.pages_without_figure) & set(sent) - read)
    out.unread_pages = sorted(set(sent) - read - set(out.pages_without_figure))
    out.rejected_pages = sorted(set(out.rejected_pages))
    return out


def figures_task(found: FigurePages) -> list[dict]:
    """figures.md의 {{DATA}}에 넣을 쪽 목록. 이미지는 이 순서로 붙인다."""
    return [{"page": p.page, "caption_numbers": p.labels} for p in found.pages]


def figures_data(checked: CheckedReadings | None, found: FigurePages) -> dict:
    """심사와 검증 자료에 `data["figures"] = ...`로 넣을 사전. RULES는 따로 <data> 바깥에 넣는다. 단계가 실패했으면 checked에 None을 준다."""
    not_seen = set(found.caption_only) | set(found.failed) | {p.page for p in found.dropped}
    if checked is None:
        not_seen |= set(found.numbers)
    else:
        not_seen |= set(checked.unread_pages)
    return {
        "readings": [r.model_dump() for r in checked.figures] if checked else [],
        "needs_check": [{"figure": d.figure, "page": d.page, "reason": d.reason,
                         **d.detail.model_dump(include={"figure_value", "quote", "explanation"}),
                         "quote_page": d.detail.page} for d in checked.needs_check] if checked else [],
        "not_seen": sorted(not_seen)}
