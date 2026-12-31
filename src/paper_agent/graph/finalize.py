"""결정적 검증. LLM이 쓴 보고서에서 근거가 확인되지 않는 것을 뺀다."""
import re
from collections import Counter
from decimal import ROUND_HALF_UP, Decimal

from ..checks.quotes import locate_quote, squash, widen_quote
from ..ingest.model import Manuscript
from ..schema import Evidence, Finding, Fix, Verification
from .figure_stage import shown_numbers

NUMBER = re.compile(r"(?<![\w.])\d+(?:[.,]\d+)*")
YEAR = re.compile(r"(?:19|20)\d\d")
# 90·95·99%가 신뢰수준이나 신뢰구간을 가리킬 때는 원고의 결과가 아니라 분석 설정값이다
LEVELS = ("90", "95", "99")
PERCENT = r"\s*(?:%|％|퍼센트|percent)"
CI_NAME = r"(?:(?<![A-Za-z])CI(?![A-Za-z])|(?i:confidence\s+(?:interval|level)s?)|신뢰\s?(?:구간|수준))"
LEVEL_AFTER = re.compile(PERCENT + r"(?:의)?\s*(?:(?:(?i:bootstrap(?:ped)?)|부트스트랩)\s*)?" + CI_NAME)
LEVEL_BEFORE = re.compile(CI_NAME + r"(?:은|는|을|를)?(?:\s+(?:of|at))?\s*[(=:]?\s*$")


def _numbers(text: str) -> set[str]:
    return {n.replace(",", "").lstrip("0") or "0" for n in NUMBER.findall(text or "")}


def clean_evidence(finding: Finding, pages: dict[int, str]) -> list[Evidence]:
    """원문에 있는 인용만 남기고 쪽 번호를 실제 위치로, 잘린 끝을 낱말 경계로 고친다."""
    kept = []
    for e in finding.evidence:
        page = locate_quote(e.quote, pages, e.page)
        if page:
            kept.append(Evidence(page=page, quote=widen_quote(e.quote, pages[page])))
    return kept


def _plain(numbers: set[str]) -> set[str]:
    """계산할 수 있는 수만. 3.2.1 같은 절 번호와 2020.6.10 같은 날짜는 뺀다."""
    return {n for n in numbers if n.count(".") < 2}


def _operands(context: str, known: set[str]) -> set[str]:
    """계산에 쓸 수치. 지적과 그 인용에 나온 것 중 원고에 있는 값만 쓴다. 원고 전체에서 고르면 우연히 맞는 짝이 너무 많다."""
    return {n for n in _plain(_numbers(context) & known) if not YEAR.fullmatch(n)}


def _recomputed(number: str, operands: set[str], percent: bool) -> bool:
    """두 수의 덧셈, 뺄셈, 곱셈, 나눗셈을 적힌 자릿수로 반올림하면 이 값이 나오는가."""
    if YEAR.fullmatch(number):
        return False
    target = Decimal(number)
    unit = Decimal(1).scaleb(target.as_tuple().exponent)
    rough = len(number.replace(".", "").lstrip("0")) < 3  # 두 자리 이하의 곱과 몫은 우연히 맞기 쉽다
    for x in operands:
        for y in operands:
            a, b, results = Decimal(x), Decimal(y), []
            if x != y and len(x) > 1 and len(y) > 1:  # 한 자리 정수를 더하고 빼는 것은 근거로 보지 않는다
                results += [a + b, a - b]
            if not rough:
                results.append(a * b)
                if b:
                    results.append(a / b * 100 if percent else a / b)
            if any(r.quantize(unit, ROUND_HALF_UP) == target for r in results if abs(r) < 10**15):
                return True
    return False


def check_example(text: str, m: Manuscript, claim: str = "", quotes: str = "", shown: str = "") -> tuple[str, str]:
    """(고친 예시, 안내). 원고에 없고 원고 수치로 계산되지도 않는 수치만 [  ]로 비운다."""
    text = text or ""
    known, stated = _numbers(" ".join([*m.pages.values(), shown])), _numbers(claim)
    operands = _operands(f"{claim} {quotes} {text}", known)
    # 지적이 먼저 계산해 둔 값(예: 두 금액의 차)은 원고 수치로 확인될 때만 다음 계산에 쓴다
    operands |= {n for n in _plain(stated - known) if _recomputed(n, operands, percent=False)}
    recomputed, claimed, blanked = [], [], []

    def check(match):
        shown = match[0]
        number = next(iter(_numbers(shown)))
        # 목록 번호 같은 한 자리 정수는 수치 주장으로 보지 않는다
        if number in known or len(number) == 1:
            return shown
        after = text[match.end():]
        if shown in LEVELS and (LEVEL_AFTER.match(after) or
                                LEVEL_BEFORE.search(text[:match.start()]) and re.match(PERCENT, after)):
            return shown
        percent = text[match.end():].lstrip().startswith(("%", "％", "퍼센트"))
        found = number in operands or bool(_plain({number})) and _recomputed(number, operands, percent)
        group = recomputed if found else claimed if number in stated else blanked
        if shown not in group:
            group.append(shown)
        return "[  ]" if group is blanked else shown

    text = NUMBER.sub(check, text)
    notes = [f"{label}: {', '.join(rows)}" for label, rows in (
        ("재계산 값, 원자료로 확인", recomputed), ("지적에서 계산한 값, 원자료로 확인", claimed),
        ("원고에서 확인되지 않아 [  ]로 비운 수치", blanked)) if rows]
    return text, " / ".join(notes)


WRONG_SUM = re.compile(r"계산|산출|산식|합계|합산|빼면|더하면|곱하면|나누면|차는|차이는")
MISSTATED = re.compile(r"적었|적혀|적힌|맞지 않|틀리|틀렸|잘못|오류|불일치|어긋")


def _abstract_numbers(m: Manuscript) -> set[str]:
    """초록의 수치. 두 자리 이하는 기간이나 쪽 번호와 우연히 겹치므로 뺀다."""
    pages = {min(m.pages, default=0)} | {n for s in m.sections if s["name"] == "abstract"
                                         for n in range(s["start_page"], s["end_page"] + 1)}
    return {n for n in _numbers(" ".join(m.pages.get(p, "") for p in pages))
            if len(n.replace(".", "")) > 2 and not YEAR.fullmatch(n)}


def settle_severity(severity: str, title: str, claim: str, quotes: str, status: str, m: Manuscript) -> str:
    """초록 수치까지 이어지는 계산 오류는 major로 올린다. 옳은 값이 원고 수치로 다시 계산될 때만 계산 오류로 본다."""
    if severity != "minor" or status != "supported" or "표기 오류" in title or not (WRONG_SUM.search(claim) and MISSTATED.search(claim)):
        return severity
    known, context = _numbers(" ".join(m.pages.values())), f"{claim} {quotes}"
    operands = _operands(context, known)
    corrected = any(len(n) > 1 and _recomputed(n, operands, percent=False) for n in _plain(_numbers(claim) - known))
    return "major" if corrected and _numbers(context) & _abstract_numbers(m) else severity


STEP = re.compile(r"(?:(?<=\s)|^)(?:([1-9])\)|([①-⑨]))\s")
MAX_STEPS = 3


def cap_steps(action: str) -> str:
    """1) 2) 3) … 또는 ① ② ③ …으로 적은 방법은 앞의 세 단계만 남긴다. 순서가 맞지 않는 괄호 번호는 건드리지 않는다."""
    expected = 1
    for m in STEP.finditer(action or ""):
        number = int(m[1]) if m[1] else ord(m[2]) - ord("①") + 1
        if number == expected:
            if expected > MAX_STEPS:
                return action[:m.start()].rstrip()
            expected += 1
    return action


def prune_evidence(evidence: list[Evidence]) -> list[Evidence]:
    """같은 쪽의 다른 인용 안에 들어 있는 짧은 인용은 뺀다. 똑같은 인용은 하나만 남긴다."""
    keys = [squash(e.quote) for e in evidence]
    return [e for i, e in enumerate(evidence)
            if not any(i != j and e.page == o.page and keys[i] in keys[j] and (keys[i] != keys[j] or j < i)
                       for j, o in enumerate(evidence))]


def _chosen(evidence: list[Evidence], quotes: list[str]) -> list[Evidence]:
    """편집자가 고른 인용. 원래 지적에 있던 것만 고를 수 있다."""
    wanted = [k for k in map(squash, quotes) if len(k) >= 12]
    return [e for e in evidence if any(k in squash(e.quote) or squash(e.quote) in k for k in wanted)]


def merge(edited, survivors: dict[str, Finding], m: Manuscript, known_papers: set[str]) -> tuple[list[Finding], list[dict]]:
    """편집 결과를 근거와 다시 묶는다. 근거, 문헌, 검증 상태는 편집자가 아니라 원래 지적에서 가져온다."""
    out, removed, used = [], [], set()
    shared = Counter(i for item in edited.items for i in set(item.source_ids))
    for item in sorted(edited.items, key=lambda i: i.priority):
        # 원인이 다른 문제를 나눌 때는 같은 출처를 다시 쓸 수 있다. 이때는 그 지적의 인용 중 자기 몫을 골라야 한다
        ids = [i for i in item.source_ids if i in survivors
               and (i not in used or (not survivors[i].contradicts_limitation and _chosen(survivors[i].evidence, item.quotes)))]
        if not ids:
            removed.append({"id": ",".join(item.source_ids), "claim": item.claim, "reason": "출처가 된 지적이 없음"})
            continue
        used.update(ids)
        sources = [survivors[i] for i in ids]
        # 모순 지적의 두 문장(한계, 단정)은 늘 앞에 남기고, 나머지 지적에서는 편집자가 고른 인용만 싣는다
        pair = [e for s in sources if s.contradicts_limitation for e in s.evidence]
        rest = [e for s in sources if not s.contradicts_limitation for e in s.evidence]
        evidence = pair + (_chosen(rest, item.quotes) or rest)
        evidence = prune_evidence(list({(e.page, e.quote): e for e in evidence}.values()))
        links = {x.paper_id: x for s in sources for x in s.literature}
        example, note = check_example(item.example_text, m, " ".join(s.claim for s in sources),
                                      " ".join(e.quote for s in sources for e in s.evidence), shown_numbers(sources))
        rank = ("verify", "minor", "major")
        severity = min(item.severity, max((s.severity for s in sources), key=rank.index), key=rank.index)
        status = "supported" if any(s.verification.status == "supported" for s in sources) else "partial"
        # 여러 항목으로 나눈 출처의 본문은 다른 항목의 계산 오류를 담고 있을 수 있어 보지 않는다
        severity = settle_severity(severity, item.title, " ".join([item.claim, *(s.claim for s in sources if shared[s.id] == 1)]),
                                   " ".join(e.quote for e in evidence), status, m)
        out.append(Finding(
            id=ids[0], category=sources[0].category, severity=severity, title=item.title, claim=item.claim,
            why_it_matters=item.why_it_matters or sources[0].why_it_matters, evidence=evidence,
            figure_evidence=list({(e.page, e.figure, e.reading): e for s in sources for e in s.figure_evidence}.values()),
            literature=[x for k, x in links.items() if k in known_papers], norm_check=sources[0].norm_check,
            author_acknowledged=any(s.author_acknowledged for s in sources),
            contradicts_limitation=any(s.contradicts_limitation for s in sources),
            absence_terms=sources[0].absence_terms, confidence=sources[0].confidence,
            verification=Verification(status=status, reason=" / ".join(s.verification.reason for s in sources)),
            fix=Fix(action=cap_steps(item.action or sources[0].fix.action), example_text=example, example_note=note,
                    effort=item.effort)))
    # 편집자가 빠뜨린 지적은 원래 문장으로 뒤에 붙인다
    for i, f in survivors.items():
        if i not in used:
            example, note = check_example(f.fix.example_text, m, f.claim, " ".join(e.quote for e in f.evidence),
                                          shown_numbers([f]))
            fix = f.fix.model_copy(update={"action": cap_steps(f.fix.action), "example_text": example, "example_note": note})
            severity = settle_severity(f.severity, f.title, f.claim, " ".join(e.quote for e in f.evidence), f.verification.status, m)
            out.append(f.model_copy(update={"severity": severity, "literature": [x for x in f.literature if x.paper_id in known_papers],
                                            "evidence": prune_evidence(f.evidence), "fix": fix}))
    return out, removed
