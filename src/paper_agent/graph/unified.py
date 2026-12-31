"""통합 검토. 코드 점검 → 그림 읽기 → 문헌 검색 → 기본 심사 → 갈림길 → 전문가 0~2명 → 검증 → 보고서.

LLM 호출은 보통 2회(기본 심사, 검증), 최대 5회(그림, 전문가 2명 포함)다. 형식 수리는 따로 센다.
상태에는 ID와 상태값만 두고 내용은 run_dir의 파일에 둔다. 보고서 형식과 결정적 검증은 예전 방식과 같은 코드를 쓴다.
"""
import hashlib
import json
import operator
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Annotated, TypedDict

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph

from ..checks.norms import DESIGNS, norms_for
from ..ingest.model import Manuscript
from ..llm.base import UsageLimitError
from ..llm.claude_cli import PaperContext
from ..llm.context import load_prompt, system_text
from ..llm.ledger import CallCapReached
from ..schema import Finding, short_title
from ..settings import UNIFIED_CALLS_PER_PAPER, UNIFIED_EXPERTS
from . import code_findings
from .build import Reviewer, data_block
from .calls import UnifiedCalls, read_json, write_json
from .routing import methods_reasons, pick, theory_reasons
from .schemas import BaseReview, Edited, EditItem, ExpertReview, UnifiedVerdicts

RANK = {"major": 0, "minor": 1, "verify": 2}
MAX_EXPERTS = 2
EXPERTS = {
    "methods": {
        "prefix": "M", "name": "방법·통계",
        "categories": "design|sampling|measurement|statistics|reliability|ethics|results_consistency",
        "scope": "연구 설계와 표집, 측정과 조작의 타당도, 분석 방법이 연구문제와 자료에 맞는지, 통계 보고와 계산, 결과가 분석에서 실제로 나왔는지."},
    "theory": {
        "prefix": "T", "name": "이론·문헌",
        "categories": "theory|literature|research_question|references|contribution",
        "scope": "이론에서 가설과 연구문제로 이어지는 논리, 개념 정의, 연구문제와 결과의 대응, 선행연구 대비 위치와 기여."},
}
PROMPTS = ("system", "unified_base", "unified_expert", "unified_finding", "unified_severity", "unified_verify")


class State(TypedDict, total=False):
    run_id: str
    route: list[str]
    experts: Annotated[dict, operator.or_]  # 전문가 → ok | failed | blocked
    done: bool


def unified_version(figures: bool = False) -> str:
    names = PROMPTS + (("figures", "figure_use") if figures else ())
    text = "".join(map(load_prompt, names)) + json.dumps(EXPERTS, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(text.encode()).hexdigest()[:8]


def with_rules(name: str) -> str:
    """심사와 검증이 같은 심각도 기준을 쓰도록 한 파일에서 끼워 넣는다."""
    text = load_prompt(name).replace("{{FINDING}}", load_prompt("unified_finding").rstrip())
    severity = load_prompt("unified_severity").rstrip()
    if name == "unified_verify":
        severity = "\n".join("   " + line for line in severity.splitlines())
    return text.replace("{{SEVERITY}}", severity)


def with_data(text: str, data: dict, **values) -> str:
    """자료는 맨 나중에 넣는다. 자료 속 글이 다른 자리표시로 읽히지 않게."""
    for key, value in values.items():
        text = text.replace("{{" + key + "}}", value)
    return text.replace("{{DATA}}", data_block(data))


def normal_practices(designs) -> dict[str, list[str]]:
    """정상 관행만. 관행 표의 problem 줄은 점검 목록이나 마찬가지라 심사와 검증에 넣지 않는다."""
    return {d: [x["text"] for x in norms_for([d])["normal"]] for d in designs}


def duplicate_groups(ids: list[str], links: dict[str, str]) -> list[list[str]]:
    """중복 표시를 묶음으로 바꾼다. 묶음의 첫 ID가 대표다.

    남은 지적끼리의 표시만 따른다. 모르는 ID, 자기 자신, 뺀 지적을 가리키는 표시는 무시하므로 그 지적은 따로 남는다.
    사슬은 끝까지 따라가고, 서로를 가리키는 고리는 먼저 나온 지적을 대표로 한다.
    """
    target = {i: links[i] for i in ids if links.get(i) in ids and links[i] != i}
    root = {}
    for i in ids:
        path, at = [], i
        while at in target and at not in path:
            path.append(at)
            at = target[at]
        root[i] = min(path[path.index(at):], key=ids.index) if at in path else at
    return [[r, *(i for i in ids if root[i] == r and i != r)] for r in ids if root[r] == r]


class UnifiedReviewer(Reviewer):
    mode = "unified"
    soften_partial = False  # 검증이 좁힌 주장에 직접 매긴 심각도를 그대로 쓴다

    def __init__(self, *args, experts=None, max_experts: int = MAX_EXPERTS, fallback: str = "", **kw):
        super().__init__(*args, **kw)
        self.version = unified_version(self.pdf is not None)
        self.experts = UNIFIED_EXPERTS if experts is None else tuple(experts)
        self.max_experts, self.fallback = max_experts, fallback

    # 자료 -------------------------------------------------------------
    def _checks(self) -> dict:
        m = self.m
        return {"limitations": [i.model_dump(include={"id", "page", "text"}) for i in m.limitations],
                "statistics": [{k: s[k] for k in ("id", "page", "statistic", "reported_p", "recomputed_p", "check")}
                               for s in m.statistics[:15]],
                "reference_checks": [{k: r[k] for k in ("id", "kind", "page", "evidence")} for r in m.reference_issues
                                     if r["kind"] != "listed_but_uncited"][:15],
                # 점검이 붙인 심각도와 검색어 목록은 심사 기준과 어긋나거나 힌트가 되므로 사실만 넘긴다
                "coder_check": [{k: c[k] for k in ("id", "check", "page", "quote")} for c in m.coder_issues],
                "tables": [{"id": t.id, "page": t.page, "markdown": t.markdown[:2500]} for t in m.tables[:8]]}

    def _literature(self) -> dict:
        saved = self.load("literature")
        return {"literature": [h for hits in saved["claims"].values() for h in hits], "literature_status": saved["status"]}

    # 노드 -------------------------------------------------------------
    def retrieve(self, state: State):
        self.progress("retrieve")
        if (self.load("literature") or {}).get("status") == "ok":
            return {}
        hits = {"status": "disabled", "claims": {}}
        if self.retriever:
            try:
                hits = self.retriever.for_manuscript(self.m)
            except Exception as exc:  # noqa: BLE001 - 문헌 검색이 안 되어도 원고 심사는 계속한다
                hits = {"status": f"failed: {type(exc).__name__}", "claims": {}}
        self.save("literature", hits)
        return {}

    def base_task(self) -> str:
        data = self._checks() | {"normal_practices": normal_practices(DESIGNS)} | self._literature() | self._figure_data()
        return with_data(with_rules("unified_base"), data, DESIGNS=", ".join(DESIGNS)) + self._guide(data)

    def base(self, state: State):
        self.progress("base")
        out = self.calls.ask("base", self.base_task(), BaseReview, self.version)
        for i, f in enumerate(out.findings, 1):
            f.id = f"B{i}"
        out.design_types = [d for d in out.design_types if d in DESIGNS]
        saved = out.model_dump()
        self.save("base", saved)  # 인용을 거르기 전의 지적. 평가는 이것을 채점한다
        self.save("map", {k: saved[k] for k in ("title", "summary", "strengths", "design_types", "research_questions",
                                                "core_claims", "risk_zones")})
        return {}

    def route(self, state: State):
        self.progress("route")
        base = self.load("base")
        reasons = {"methods": methods_reasons(self.m, base, self.load("figures")),
                   "theory": theory_reasons(self.m, base, self.load("literature"))}
        out = pick(reasons, self.experts, self.max_experts, self.fallback)
        self.save("routing", out)
        return {"route": [r["expert"] for r in out["picked"]]}

    def expert_task(self, name: str) -> str:
        spec, base = EXPERTS[name], self.load("base")
        reasons = next(r["reasons"] for r in self.load("routing")["picked"] if r["expert"] == name)
        checks = self._checks()
        keep = ("limitations", "statistics", "coder_check", "tables") if name == "methods" else ("limitations", "reference_checks")
        data = {"called_because": reasons,
                "base_findings": [{k: f[k] for k in ("id", "category", "severity", "title", "claim", "evidence")} for f in base["findings"]],
                "risk_zones": [z for z in base["risk_zones"] if z["area"] == name],
                "normal_practices": normal_practices(base["design_types"])} | {k: checks[k] for k in keep}
        if name == "theory":
            data |= {k: base[k] for k in ("research_questions",)}
            data |= {"core_claims": [{k: c[k] for k in ("id", "page", "claim")} for c in base["core_claims"]]} | self._literature()
        data |= self._figure_data()
        return with_data(with_rules("unified_expert"), data, NAME=spec["name"], SCOPE=spec["scope"],
                         CATEGORIES=spec["categories"]) + self._guide(data)

    def consult(self, name: str) -> str:
        """예외를 밖으로 던지지 않는다. LangGraph는 병렬 노드 하나가 실패하면 나머지를 취소하기 때문이다."""
        try:
            out = self.calls.ask(f"expert_{name}", self.expert_task(name), ExpertReview, self.version)
        except (UsageLimitError, CallCapReached) as exc:
            self.stopped = exc
            return "blocked"
        except Exception as exc:  # noqa: BLE001 - 전문가가 실패해도 기본 심사로 보고서를 만든다
            self.save(f"expert_{name}_error", {"error": type(exc).__name__, "reason": getattr(exc, "reason", "")})
            return "failed"
        for i, f in enumerate(out.findings, 1):
            f.id = f"{EXPERTS[name]['prefix']}{i}"
        self.save(f"expert_{name}", out.model_dump())
        return "ok"

    def expert_node(self, name: str):
        def node(state: State):
            self.progress(f"expert_{name}")
            return {"experts": {name: self.consult(name)}}
        return node

    def gather(self, state: State):
        """한도에 막힌 전문가만 다시 부르고, 모든 지적을 검증 후보로 모은다. 재개하면 여기서 이어진다."""
        status = dict(state.get("experts") or {})
        for name in [n for n, s in status.items() if s == "blocked"]:
            status[name] = self.consult(name)
        if "blocked" in status.values():
            raise self.stopped or UsageLimitError("LLM 한도 때문에 멈췄습니다. 한도가 풀리면 이어서 실행하세요.")
        rows = list(self.load("base")["findings"])
        for name in EXPERTS:
            rows += self.load(f"expert_{name}")["findings"] if status.get(name) == "ok" else []
        kept, removed = [], []
        papers = {h["paper_id"] for hits in self.load("literature")["claims"].values() for h in hits}
        for raw in rows + [f.model_dump() for f in code_findings.figure_findings(self.load("figures"))]:
            f = Finding.model_validate(raw)
            self._ground(f)
            f.literature = [x for x in f.literature if x.paper_id in papers]
            if f.evidence or f.figure_evidence:
                kept.append(f.model_dump())
            else:
                removed.append({"id": f.id, "claim": f.claim, "reason": "인용문을 원고에서 찾지 못함"})
        self.save("candidates", kept)
        self.save("removed_quotes", removed)
        return {"experts": status}

    def _check_verdict(self, v: dict) -> dict:
        refuted = v["status"] == "refuted"
        v = super()._check_verdict(v)
        if refuted and v["status"] == "partial":  # 검증이 고른 판정이 아니라 코드가 보류한 것이다
            v["severity"] = "verify"
        return v

    def verify(self, state: State):
        self.progress("verify")
        found = self.load("candidates")
        if not (found or self.m.limitations):
            self.save("verdicts", {})
            self.save("overall", [])
            return {}
        data = {"findings": self._claims_for_check(found), "normal_practices": normal_practices(self.load("map")["design_types"]),
                "limitations": self._checks()["limitations"]} | self._figure_data()
        task = with_data(with_rules("unified_verify"), data) + self._guide(data)
        out = self.calls.ask("verify", task, UnifiedVerdicts, self.version)
        self.save("limitations_review", [x.model_dump() for x in out.limitations])
        self.save("overall", [x.model_dump() for x in out.overall])
        self.save("verdicts", {v.id: self._check_verdict(v.model_dump()) for v in out.verdicts})
        return {}

    # 보고서 -----------------------------------------------------------
    def _overall(self, keep: dict[str, Finding], items: list[EditItem]) -> str:
        """남은 지적에만 기댄 문장으로 총평을 만든다."""
        if not keep:
            return "검증을 통과한 지적이 없습니다."
        kept = [s["text"] for s in self.load("overall") if s["text"] and s["finding_ids"] and set(s["finding_ids"]) <= set(keep)]
        return " ".join(kept) or f"검증을 통과한 지적은 {len(items)}개입니다. 가장 먼저 볼 것은 “{items[0].title}”입니다."

    def compose(self) -> Edited:
        """검증 결과로 병합 지시를 만든다. 근거를 합치고 수치를 확인하는 일은 merge가 한다."""
        keep, _, _ = self.survivors()
        verdicts, ids = self.load("verdicts"), list(keep)
        groups = duplicate_groups(ids, {i: (verdicts[i].get("duplicate_of") or "") for i in ids})
        items = []
        for group in groups:
            # 한계와 결론의 모순은 두 문장이 함께 실려야 하므로 그 주장을 대표로 쓴다
            group.sort(key=lambda i: not keep[i].contradicts_limitation)
            f = keep[group[0]]
            items.append(EditItem(
                source_ids=group, severity=min((keep[i].severity for i in group), key=RANK.get),
                priority=min(verdicts[i].get("priority") or 99 for i in group), title=short_title(f.model_dump()),
                claim=f.claim, why_it_matters=f.why_it_matters, action=f.fix.action, example_text=f.fix.example_text,
                effort=f.fix.effort))
        items.sort(key=lambda x: (RANK[x.severity], x.priority))
        for i, item in enumerate(items, 1):
            item.priority = i
        return Edited(overall=self._overall(keep, items), items=items, reviewer_questions=self.load("base")["reviewer_questions"])

    def order(self, findings, edited) -> None:
        findings.sort(key=lambda f: RANK[f.severity])  # 병합하면서 심각도가 오른 지적도 제자리에 둔다

    def failed_reviewers(self, state: State) -> list[str]:
        return [f"{EXPERTS[n]['name']} 전문가의 추가 심사가 실패해 빠졌습니다. 기본 심사의 결과는 그대로 실었습니다."
                for n, s in (state.get("experts") or {}).items() if s != "ok"]

    def extra_unchecked(self) -> list[str]:
        return list(self.load("base")["not_checked"])

    def extra_report(self) -> dict:
        return {"routing": self.load("routing")["picked"], "repair_calls": self.calls.repairs}

    def finalize(self, state: State):
        self.save("edited", self.compose().model_dump())
        return super().finalize(state)


def build_unified(r: UnifiedReviewer, checkpointer=None):
    g = StateGraph(State)
    for name in ("figures", "retrieve", "base", "route", "gather", "verify", "finalize"):
        g.add_node(name, getattr(r, name))
    g.add_edge(START, "figures")
    for a, b in (("figures", "retrieve"), ("retrieve", "base"), ("base", "route"), ("gather", "verify"),
                 ("verify", "finalize"), ("finalize", END)):
        g.add_edge(a, b)
    nodes = [f"expert_{name}" for name in EXPERTS]
    for name in EXPERTS:
        g.add_node(f"expert_{name}", r.expert_node(name))
        g.add_edge(f"expert_{name}", "gather")
    g.add_conditional_edges("route", lambda s: [f"expert_{n}" for n in s["route"]] or ["gather"], [*nodes, "gather"])
    return g.compile(checkpointer=checkpointer)


def run_unified(manuscript: Manuscript, run_dir: Path, backend, *, run: str = "", retriever=None, progress=None,
                stages: dict | None = None, pdf: Path | None = None, experts=None, max_experts: int = MAX_EXPERTS) -> dict:
    """한 편을 끝까지 실행한다. 같은 run_dir로 다시 부르면 멈춘 곳부터 이어진다. experts로 부를 수 있는 전문가를 좁힌다."""
    run_dir = Path(run_dir)
    run_dir.mkdir(parents=True, exist_ok=True)
    run = run or run_dir.name
    write_json(run_dir / "manuscript.json", manuscript.model_dump())
    with PaperContext(system_text(manuscript.pages)) as context, \
            closing(sqlite3.connect(run_dir / "checkpoint.sqlite", check_same_thread=False)) as db:
        cap = UNIFIED_CALLS_PER_PAPER if pdf else UNIFIED_CALLS_PER_PAPER - 1
        calls = UnifiedCalls(backend, context, run_dir, run, cap=cap, last_stage="verify", mode="unified", stages=stages)
        reviewer = UnifiedReviewer(manuscript, run_dir, calls, retriever, progress=progress, pdf=pdf,
                                   experts=experts, max_experts=max_experts)
        graph = build_unified(reviewer, SqliteSaver(db))
        config = {"configurable": {"thread_id": run}, "max_concurrency": 2}
        state = graph.get_state(config)
        if state.values.get("done"):
            return read_json(run_dir / "report.json")
        graph.invoke(None if state.next else {"run_id": run, "experts": {}}, config)
    return read_json(run_dir / "report.json")
