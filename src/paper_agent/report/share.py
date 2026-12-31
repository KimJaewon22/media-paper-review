"""다른 사람에게 주는 보고서의 내용. PDF와 DOCX가 이 모델 하나를 같이 쓴다.

넣지 않는 것: 작업 id, PC 경로, 모델 설정, 검증에서 뺀 지적. 확인하지 못한 것과 경고는 늘 넣는다.
"""
import re
from dataclasses import dataclass, field
from datetime import date

from ..schema import short_title
from .render import (
    CITED,
    CONTRADICTS,
    EFFORT,
    HIDDEN_WARNING,
    KCI_NOTICE,
    NORMS_DRAFT,
    SEVERITY,
    _paper_block,
    _reading_blocks,
    _related_blocks,
    _routing_blocks,
    _solvable_blocks,
    figure_cite,
    kci_shown,
    must_fix,
)

DISCLAIMER = "AI가 만든 사전 점검이며 학술지의 심사 결과가 아닙니다"
_STEP = re.compile(r"(?:(?<=\s)|^)(?:([1-9])\)|([①-⑨]))\s*")
COMPARE_UNFINISHED = "선행연구 비교는 아직 끝나지 않았습니다."
COMPARE_LIMIT = ("인용문이 양쪽에 있는지만 확인했고 비교 해석은 확인하지 않았습니다. "
                 "보낸 조각에 없다는 이유로 선행연구가 하지 않았다는 뜻은 아닙니다.")
KINDS = {"same": "같은 점", "different": "다른 점", "explain": "원고에서 설명할 것", "strengthen": "보강할 수 있는 부분"}
ASPECTS = {"question": "연구 문제", "sample": "표본", "measure": "측정", "analysis": "분석", "result": "결과"}


@dataclass
class Card:
    id: str
    severity: str
    label: str
    title: str
    claim: str
    why: str
    effort: str
    intro: str                         # 번호가 시작되기 전의 글
    steps: list[str]
    example: str
    note: str
    evidence: list[tuple[int, str]]
    figures: list[tuple[int, str, str]]  # (쪽, 설명, 읽은 내용)
    extra: list[str] = field(default_factory=list)  # 모순 지적의 설명, 관련 문헌

    @property
    def pages(self) -> list[int]:
        return sorted({p for p, _ in self.evidence} | {p for p, _, _ in self.figures})


@dataclass
class Share:
    title: str
    day: date
    overall: str
    warnings: list[str]
    top: list[Card]
    rest: list[Card]
    excluded: list[str]                # 뺀 지적을 알리는 문장
    strengths: list[str]
    appendix: list[tuple]              # render.blocks()의 (종류, 글[, 주소])에 label, item, cite(이름, 인용문, 원고 쪽)를 더한 것
    not_checked: list[str]

    @property
    def cards(self) -> list[Card]:
        return sorted(self.top + self.rest, key=lambda c: (len(c.id), c.id))

    def counts(self) -> str:
        parts = [f"{label} {sum(c.severity == key for c in self.cards)}" for key, label in SEVERITY.items()
                 if any(c.severity == key for c in self.cards)]
        return f"지적 {len(self.cards)}개" + (": " + ", ".join(parts) if parts else "")


def steps(action: str) -> tuple[str, list[str]]:
    """"1) … 2) …"나 "① … ② …"처럼 1부터 차례로 적힌 방법만 목록으로 나눈다."""
    action = (action or "").strip()
    marks, expected = [], 1
    for m in _STEP.finditer(action):
        number = int(m[1]) if m[1] else ord(m[2]) - ord("①") + 1
        if number == expected:
            marks.append(m)
            expected += 1
    if len(marks) < 2:
        return action, []
    ends = [m.start() for m in marks[1:]] + [len(action)]
    return action[:marks[0].start()].strip(), [action[m.end():end].strip() for m, end in zip(marks, ends, strict=True)]


def _card(f: dict, titles: dict) -> Card:
    fix = f.get("fix") or {}
    title, claim = short_title(f), f.get("claim", "")
    intro, rows = steps(fix.get("action", ""))
    severity = f.get("severity") if f.get("severity") in SEVERITY else "minor"
    extra = [CONTRADICTS] if f.get("contradicts_limitation") else []
    for link in f.get("literature") or []:
        name = titles.get(link.get("paper_id"), link.get("paper_id", ""))
        extra.append(f"관련 문헌: {name}" + (f" ({link['relation']})" if link.get("relation") else ""))
    return Card(
        id=re.sub(r"[^A-Za-z0-9-]", "", str(f.get("id", ""))), severity=severity, label=SEVERITY[severity], title=title,
        claim="" if claim.rstrip(".") == title else claim, why=f.get("why_it_matters", ""),
        effort=EFFORT.get(fix.get("effort"), "중간"), intro=intro, steps=rows, example=fix.get("example_text", ""),
        note=fix.get("example_note", ""),
        evidence=[(e.get("page"), e.get("quote", "")) for e in f.get("evidence") or []],
        figures=[(e.get("page"), figure_cite(e), e.get("reading", "")) for e in f.get("figure_evidence") or []],
        extra=extra)


def _compare_blocks(compare: dict) -> list[tuple]:
    """own_papers.compare_own의 결과. 못 읽은 것, 못 실은 것, 뺀 것은 상태와 관계없이 적는다."""
    status = compare.get("status")
    out = [("h2", "선행연구 비교")]
    if status == "ok":
        out.append(("p", COMPARE_LIMIT))
    else:
        if status == "blocked":
            out.append(("p", COMPARE_UNFINISHED))
        if compare.get("message"):
            out.append(("p", compare["message"]))
    out += [("p", f"비교에 넣지 못한 파일: {s.get('file', '')} ({s.get('reason', '')})") for s in compare.get("skipped") or []]
    out += [("warn", w) for w in compare.get("warnings") or []]
    if compare.get("removed"):
        out.append(("p", f"인용문 확인에서 뺀 비교 항목 {len(compare['removed'])}개"))

    for paper in compare.get("papers") or []:
        name = paper.get("file", "")
        out += [("h3", f"{paper.get('id', '')} · {name}" if paper.get("id") else name), ("p", CITED.get(paper.get("cited"), CITED["unknown"]))]
        if paper.get("omitted"):
            pages = ", ".join(f"{o.get('page')}쪽 {o.get('chunks')}개" for o in paper["omitted"])
            out.append(("p", f"길이 제한으로 조각 {paper.get('chunks_total')}개 중 {paper.get('chunks_sent')}개만 실었습니다. "
                             f"빠진 쪽: {pages}"))
        if paper.get("hidden_pages"):
            pages = ", ".join(f"{n}쪽" for n in paper["hidden_pages"])
            out.append(("warn", f"이 선행연구 PDF에서 화면에 보이지 않는 글자를 발견했습니다: {pages}"))
        out += [("warn", w) for w in paper.get("warnings") or []]
        items = paper.get("items") or []
        if status == "ok" and not items:
            out.append(("p", "확인된 비교 항목이 없습니다."))
        for kind, heading in KINDS.items():
            group = [i for i in items if i.get("kind") == kind]
            if group:
                out.append(("label", heading))
            for item in group:
                aspect = ASPECTS.get(item.get("aspect"))
                out.append(("item", (f"{aspect}: " if aspect else "") + item.get("text", "")))
                for side, source in (("manuscript", "원고"), ("prior", name)):
                    cite = item.get(side) or {}
                    number = cite.get("page")
                    label = source if number is None else f"{source} {number}쪽"
                    # 선행연구의 쪽은 붙인 원고로 이어지면 안 되므로 쪽 번호를 넘기지 않는다
                    out.append(("cite", label, cite.get("quote", ""), number if side == "manuscript" else None))
    return out


def build(report: dict, *, day: date, brief: bool = False, wrong: set[str] = frozenset(), reading: dict | None = None,
          compare: dict | None = None) -> Share:
    """wrong은 공유본에서 뺄 지적 id(내 판정 "틀림"). 지적 번호와 '꼭 고칠 것' 기준은 화면과 같다."""
    findings = report.get("findings") or []
    top = set(must_fix(findings))
    kept = [f for f in findings if f.get("id") not in wrong]
    dropped_wrong = len(findings) - len(kept)
    major = [f for f in kept if f.get("severity") == "major"] if brief else kept
    excluded = []
    if dropped_wrong:
        excluded.append(f"직접 '틀림'으로 판정한 지적 {dropped_wrong}개는 뺐습니다.")
    if brief:
        excluded.append(f"간단히 보기라서 중대 지적만 실었습니다. 보통·확인 필요 지적 {len(kept) - len(major)}개는 뺐습니다.")
        compared = " 선행연구 비교," if (compare or {}).get("status") == "ok" else ""
        excluded.append(f"해결할 수 있는 한계, 문헌,{compared} 심사위원 질문은 '전체' 보고서에 있습니다.")
        if compare and not compared:  # 끝내지 못한 비교를 전체에 있다고 하지 않는다
            excluded.append(COMPARE_UNFINISHED if compare.get("status") == "blocked"
                            else compare.get("message") or "선행연구를 비교하지 못했습니다.")
    if len(major) != len(findings):
        excluded.append("총평은 빼기 전의 지적을 모두 두고 쓴 글입니다.")

    warnings = [] if report.get("norms_verified") else [NORMS_DRAFT]
    hidden = report.get("hidden_text") or []
    if hidden:
        warnings.append(HIDDEN_WARNING + " " + ", ".join(f"{h.get('page')}쪽 {h.get('reason')} {h.get('count')}자" for h in hidden))

    papers = report.get("literature") or []
    titles = {p.get("paper_id"): p.get("title") or p.get("paper_id") for p in papers}
    cards = [_card(f, titles) for f in major]
    ids_top = {re.sub(r"[^A-Za-z0-9-]", "", str(i)) for i in top}

    appendix = []
    if not brief:
        appendix += _routing_blocks(report)
        if report.get("solvable_limitations") is not None:
            appendix += _solvable_blocks(report["solvable_limitations"])
        if report.get("mode") != "quick":
            missing = [p for p in papers if not p.get("already_cited")]
            appendix.append(("h2", "빠졌을 수 있는 문헌"))
            if report.get("literature_scope"):
                appendix.append(("p", report["literature_scope"]))
            appendix += [_paper_block(p) for p in missing] or [("p", "제시할 문헌이 없습니다.")]
        if report.get("related_literature"):
            appendix += _related_blocks(report["related_literature"])
        if reading:
            appendix += _reading_blocks(reading)
        if compare is not None:
            appendix += _compare_blocks(compare)
        if report.get("reviewer_questions"):
            appendix.append(("h2", "심사위원이 물을 수 있는 질문"))
            for q in report["reviewer_questions"]:
                appendix.append(("h3", q.get("question", "")))
                if q.get("answer_hint"):
                    appendix.append(("p", "답변 준비: " + q["answer_hint"]))

    if kci_shown(report, major, reading, brief=brief):
        appendix.append(("p", KCI_NOTICE))

    return Share(title=report.get("title") or "원고 검토 보고서", day=day, overall=report.get("overall") or "",
                 warnings=warnings, top=[c for c in cards if c.id in ids_top], rest=[c for c in cards if c.id not in ids_top],
                 excluded=excluded, strengths=list(report.get("strengths") or []), appendix=appendix,
                 not_checked=list(report.get("not_checked") or []))


def file_stem(title: str, day: date) -> str:
    """"논문제목_사전점검_날짜". 파일 이름에 못 쓰는 글자는 뺀다."""
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f\x7f\ud800-\udfff]', " ", title or "")
    name = " ".join(name.split())[:60].rstrip(" .").lstrip(" .")
    return f"{name or '원고'}_사전점검_{day:%Y%m%d}"
