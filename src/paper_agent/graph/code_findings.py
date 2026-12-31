"""코드가 확인한 어긋남을 검증에 넘길 후보 지적으로 만든다. LLM을 부르지 않는다.

추출 오류로 보이는 것은 넣지 않고, 기본 심사가 같은 문제를 이미 적었으면 넣지 않는다. 심각도는 '보통'에서 시작한다.
측정 결과는 docs/results/code-findings.md에 있다.
"""
import re

from ..checks import statcheck
from ..ingest.model import Manuscript
from ..schema import Evidence, FigureEvidence, Finding, Fix

ENABLED = ("references", "statistics", "figures")  # 원본에서 잘못 잡는 게 많은 종류는 여기서 뺀다
AGAINST = {"text": "본문", "table": "표", "caption": "캡션"}
_MONTHS = {"january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
           "november", "december", "spring", "summer", "fall", "autumn", "winter"}
_MAX_LISTED = 12


def figure_findings(figures: dict | None) -> list[Finding]:
    """그림 읽기에서 코드가 확인한 어긋남."""
    checked = (figures or {}).get("checked") or {}
    out = []
    for r in checked.get("figures", []):
        for x in r["inconsistencies"]:
            name = f"그림 {r['figure']}" if r["figure"] else f"{r['page']}쪽 그림"
            out.append(Finding(
                id=f"G{len(out) + 1}", category="results_consistency", severity="minor",
                title=f"{name}과 {AGAINST[x['against']]}의 내용이 맞지 않음",
                claim=x["explanation"] or f"{name}의 내용이 {x['page']}쪽의 서술과 맞지 않는다.",
                evidence=[Evidence(page=x["page"], quote=x["quote"])],
                figure_evidence=[FigureEvidence(figure=r["figure"], page=r["page"],
                                                reading=x["figure_value"] or x["explanation"])],
                fix=Fix(action="원자료로 옳은 쪽을 확인해 그림이나 원고를 고친다.", effort="low")))
    return out


def _said(f: Finding) -> str:
    return " ".join([f.title, f.claim, *(e.quote for e in f.evidence)])


# 참고문헌 -----------------------------------------------------------
def _surname(label: str) -> str:
    """추출 오류로 보이면 빈 문자열. 'al.'s', 달 이름, 머리글자만 있는 대문자 낱말은 저자로 보지 않는다."""
    name = re.split(r"\s+(?:et\s+al\b|and\b|외)|\s*[&,·․・ㆍ‧]", label.strip(), maxsplit=1)[0].strip()
    if len(name) < 2 or not (name[0].isupper() or "가" <= name[0] <= "힣"):
        return ""
    if name.casefold().rstrip(".") in _MONTHS or (name.isascii() and name.isupper()) or re.search(r"\bal\.", name):
        return ""
    return name


def _cite_quote(page_text: str, name: str, year: str) -> str:
    """원문에서 그 인용이 있는 자리. 점검의 evidence는 다시 조립한 글이라 그대로 인용할 수 없다."""
    found = re.search(re.escape(name) + r"[\s\S]{0,60}?" + re.escape(year), page_text)
    if not found:
        return ""
    # 괄호 인용에서 이름 앞에 다른 낱말이 있으면 긴 자료 이름의 뒷부분만 읽은 것이다(예: '(영화소비자 형태조사, 2018)')
    if re.match("[가-힣]", name) and re.search(r"[(;][^(),;]*[가-힣]\s+$", page_text[max(0, found.start() - 40):found.start()]):
        return ""
    start = max(0, found.start() - 30)
    if start:
        space = re.compile(r"\s").search(page_text, start, found.start())
        start = space.end() if space else found.start()
    return page_text[start:found.end()].strip()


def _missing_references(m: Manuscript, kept: list[Finding]) -> list[Finding]:
    rows = []
    for r in m.reference_issues:
        if r["kind"] != "cited_but_missing":
            continue
        found = re.match(r"\[p\.\d+\] (.+) \(((?:19|20)\d\d[a-z]?)\)$", r["evidence"])
        if not found:
            continue
        label, year = found[1], found[2]
        name = _surname(label)
        quote = name and _cite_quote(m.pages.get(r["page"], ""), name, year)
        if not quote:
            continue
        if any(name in _said(f) and year[:4] in _said(f) and (f.category == "references" or "참고문헌" in _said(f))
               for f in kept):
            continue
        rows.append((f"{label} ({year})", r["page"], quote))
    if not rows:
        return []
    listed = ", ".join(f"{label} {page}쪽" for label, page, _ in rows[:_MAX_LISTED])
    more = f" 외 {len(rows) - _MAX_LISTED}건" if len(rows) > _MAX_LISTED else ""
    return [Finding(
        id="C1", category="references", severity="minor",
        title=f"본문에 인용한 문헌 {len(rows)}건이 참고문헌에서 확인되지 않음",
        claim=f"본문 인용에 대응하는 참고문헌 항목을 찾지 못했다: {listed}{more}.",
        evidence=[Evidence(page=page, quote=quote) for _, page, quote in rows[:_MAX_LISTED]],
        fix=Fix(action="각 인용의 참고문헌 항목을 확인해 빠진 것은 넣고, 저자명과 연도 표기를 본문과 맞춘다.", effort="low"))]


# 통계 ---------------------------------------------------------------
def _within_rounding(row: dict, between: str) -> bool:
    """통계량도 반올림된 값이다. 그 반올림 범위 안에서 보고한 p가 나오면 어긋남이 아니다."""
    found = statcheck._STAT_RE.fullmatch(row["statistic"])
    g = found.groupdict()
    raw = next(g[k] for k in ("tv", "fv", "cv", "rv", "zv") if g[k] is not None)
    half = 0.5 * 10 ** -len(raw.partition(".")[2])
    values = [max(abs(float(raw)) - half, 0.0), abs(float(raw)) + half]
    kind = row["kind"]
    if g["r"] is not None:
        df1, df2 = float(g["rdf"]), None
        values = [v * (df1 / (1 - v * v)) ** 0.5 for v in values if v < 1]
        kind = "t"
    else:
        df1 = float(g["tdf"] or g["fdf1"] or g["cdf"] or 0) or None
        df2 = float(g["fdf2"]) if g["fdf2"] else None
    ps = [statcheck._p_value(kind, v, df1, df2, row["one_tailed"]) for v in values]
    op, number = row["reported_p"][0], float(row["reported_p"][1:])
    if op == "<":
        return number <= 0 or min(ps) < number  # p < .000은 0에 가깝다는 관용 표기다
    if op == ">":
        return max(ps) > number
    digits = re.search(r"\.(\d+)", between)
    tolerance = 0.5 * 10 ** -len(digits[1]) if digits else 0.005
    return min(ps) - tolerance <= number <= max(ps) + tolerance


def _statistic_quote(row: dict, page_text: str) -> tuple[str, str]:
    """(원문 구간, 통계량 뒤의 p 표기). p가 다른 통계량의 것일 수 있으면 빈 문자열."""
    text = statcheck._normalize(page_text)  # 글자 수가 원문과 같다
    at = text.find(row["statistic"])
    if at < 0:
        return "", ""
    end = at + len(row["statistic"])
    p = statcheck._P_RE.search(text, end)
    if not p or p.start() - end > 60 or statcheck._STAT_RE.search(text, end, p.start()):
        return "", ""
    return page_text[at:p.end()], p[0]


def _statistics(m: Manuscript, kept: list[Finding]) -> list[Finding]:
    out = []
    for row in m.statistics:
        if row["check"] not in ("decision_error", "p_value_mismatch"):
            continue
        quote, reported = _statistic_quote(row, m.pages.get(row["page"], ""))
        if not quote or _within_rounding(row, reported):
            continue
        value = row["statistic"].split("=")[-1].strip().lstrip("-−")
        if any(f.category in ("statistics", "results_consistency") and value in _said(f)
               and re.search(r"(?<![A-Za-z])p(?![A-Za-z])|유의", _said(f)) for f in kept):
            continue
        p = row["recomputed_p"]
        computed = "< .001" if p < 0.001 else f"= {p:.3f}"
        out.append(Finding(
            id=f"C{len(out) + 2}", category="statistics", severity="minor",
            title=f"{row['statistic']}의 p값이 다시 계산한 값과 다름",
            claim=(f"{row['statistic']}에서 다시 계산한 p {computed}인데 원고에는 {reported}로 적혀 있다."
                   + (" 유의성 판단이 달라진다." if row["check"] == "decision_error" else "")),
            evidence=[Evidence(page=row["page"], quote=quote)],
            fix=Fix(action="분석 출력에서 통계량, 자유도, p값을 확인해 고친다.", effort="low")))
    return out


# 그림 ---------------------------------------------------------------
def _same_figure(new: Finding, old: Finding) -> bool:
    fig = new.figure_evidence[0]
    named = bool(fig.figure) and re.search(rf"(?:그림|Figure|Fig\.?)\s*{re.escape(fig.figure)}(?!\d)", _said(old), re.I)
    if not (named or any((e.figure, e.page) == (fig.figure, fig.page) for e in old.figure_evidence)):
        return False
    quote = re.sub(r"\s+", "", new.evidence[0].quote)
    return any(quote in (q := re.sub(r"\s+", "", e.quote)) or q in quote for e in old.evidence)


def build(m: Manuscript, figures: dict | None, kept: list[Finding], enabled=ENABLED) -> list[Finding]:
    """kept는 기본 심사의 지적 가운데 근거가 확인된 것."""
    out = []
    if "references" in enabled:
        out += _missing_references(m, kept)
    if "statistics" in enabled:
        out += _statistics(m, kept)
    if "figures" in enabled:
        out += [g for g in figure_findings(figures) if not any(_same_figure(g, f) for f in kept)]
    return out
