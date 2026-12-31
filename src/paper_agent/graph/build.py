"""온라인 흐름(LangGraph). 상태에는 ID와 상태값만 두고, 내용은 run_dir의 파일에 둔다."""
import hashlib
import json
import operator
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Annotated, TypedDict

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph

from ..checks.absence import find_terms
from ..checks.norms import DESIGNS, norms_for, norms_verified, pitfalls_for, standards_for
from ..checks.quotes import locate_quote, widen_quote
from ..ingest.model import Manuscript
from ..llm.base import LLMError, UsageLimitError
from ..llm.claude_cli import PaperContext
from ..llm.context import load_prompt, neutralize, system_text
from ..llm.ledger import CallCapReached
from ..schema import Evidence, Finding, short_title
from ..settings import CALLS_PER_PAPER, CLI_LABELS, STAGE_LABELS
from . import figure_stage
from .calls import PaperCalls, read_json, write_json
from .finalize import clean_evidence, merge
from .limits import check_limitation, contradiction_claim, solvable_limitations
from .roles import ROLES
from .schemas import Edited, PaperMap, RoleReview, Verdicts

LIMITATION_KEYS = ("limitation", "limitation_quote", "overclaim_page", "overclaim_quote")
PROMPT_FILES = ("system", "analyze", "review_common", "verify", "recheck", "edit", "single", "quick_extra")


class State(TypedDict, total=False):
    run_id: str
    reviewers: Annotated[dict, operator.or_]  # 역할 → ok | failed | blocked
    to_recheck: list[str]
    done: bool


class Options(TypedDict, total=False):
    """평가용 제거 실험(D1 문헌 없음, D2 검증 없음)."""
    no_rag: bool
    no_verify: bool


def prompt_version(figures: bool = False) -> str:
    names = PROMPT_FILES + (("figures", "figure_use") if figures else ())
    text = "".join(load_prompt(p) for p in names) + json.dumps(ROLES, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(text.encode()).hexdigest()[:8]


def fill(name: str, **values) -> str:
    text = load_prompt(name)
    for key, value in values.items():
        text = text.replace("{{" + key + "}}", value)
    return text


def data_block(value) -> str:
    return neutralize(json.dumps(value, ensure_ascii=False, indent=1))


class Reviewer:
    """논문 한 편의 실행. 노드는 파일을 읽고 파일을 쓴다."""
    mode = "precise"
    soften_partial = True  # 일부만 맞은 중대 지적을 '확인 필요'로 내린다

    def __init__(self, manuscript: Manuscript, run_dir: Path, calls: PaperCalls, retriever=None,
                 options: Options | None = None, progress=None, pdf: Path | None = None):
        self.pdf = pdf  # 있으면 그림 읽기를 한다. 평가 스크립트는 주지 않는다
        self.m, self.dir, self.calls = manuscript, Path(run_dir), calls
        self.retriever, self.options = retriever, options or {}
        self.version, self.progress = prompt_version(pdf is not None), progress or (lambda stage: None)
        self.stopped: Exception | None = None  # 심사 중에 걸린 한도. 재개 시각을 화면까지 전한다

    def load(self, name, default=None):
        return read_json(self.dir / f"{name}.json", default)

    def save(self, name, value):
        write_json(self.dir / f"{name}.json", value)

    # 노드 -------------------------------------------------------------
    def analyze(self, state: State):
        self.progress("analyze")
        paper = self.calls.ask("analyze", load_prompt("analyze"), PaperMap, self.version)
        paper.design_types = [d for d in paper.design_types if d in DESIGNS]
        self.save("map", paper.model_dump())
        return {}

    def retrieve(self, state: State):
        self.progress("retrieve")
        hits = {"status": "disabled", "claims": {}}
        if self.retriever and not self.options.get("no_rag"):
            try:
                hits = self.retriever.for_claims(self.load("map")["core_claims"], self.m)
            except Exception as exc:  # noqa: BLE001 - 문헌 검색이 안 되어도 원고 심사는 계속한다
                hits = {"status": f"failed: {type(exc).__name__}", "claims": {}}
        self.save("literature", hits)
        return {}

    def figures(self, state: State):
        """심사 앞에서 그림을 한 번 읽는다. 결과는 실패까지 저장해 재개할 때 다시 부르지 않는다."""
        if self.pdf is None or self.load("figures") is not None:
            return {}
        task_of = lambda rows: fill("figures", DATA=data_block(rows))  # noqa: E731
        self.save("figures", figure_stage.read_figures(self.pdf, self.m.pages, self.calls, task_of, self.version,
                                                       self.progress))
        return {}

    def _figure_data(self) -> dict:
        data = figure_stage.prompt_data(self.load("figures"))
        return {} if data is None else {"figures": data}

    def _guide(self, data: dict) -> str:
        return figure_stage.guide() if "figures" in data else ""

    def _ground(self, f: Finding) -> None:
        """근거를 원문과 읽은 그림에 맞춰 거른다."""
        f.evidence = clean_evidence(f, self.m.pages)
        f.figure_evidence = figure_stage.grounded(f, self.load("figures"))

    def _role_data(self, role: str) -> dict:
        paper, m = self.load("map"), self.m
        designs = paper["design_types"]
        data = {"design_types": designs, "limitations": [i.model_dump(include={"id", "page", "text"}) for i in m.limitations],
                "risk_zones": [z for z in paper["risk_zones"] if z["area"] == role]}
        if role == "theory":
            data |= {"research_questions": paper["research_questions"], "literature": self.load("literature")["claims"],
                     "literature_status": self.load("literature")["status"],
                     "reference_checks": [{k: r[k] for k in ("id", "kind", "page", "evidence")} for r in m.reference_issues
                                          if r["kind"] != "listed_but_uncited"][:15]}
        elif role == "methods":
            data |= {"key_numbers": paper["key_numbers"], "reporting_standards": standards_for(designs),
                     "method_pitfalls": pitfalls_for(designs), "coder_check": m.coder_issues,
                     "statistics": [{k: s[k] for k in ("id", "page", "statistic", "reported_p", "recomputed_p", "check")}
                                    for s in m.statistics[:15]],
                     "tables": [{"id": t.id, "page": t.page, "markdown": t.markdown[:2500]} for t in m.tables[:8]]}
        else:
            data |= {"norms": norms_for(designs), "core_claims": [{k: c[k] for k in ("id", "page", "claim")}
                                                                  for c in paper["core_claims"]]}
        return data

    def review(self, role: str) -> str:
        """예외를 밖으로 던지지 않는다. LangGraph는 병렬 노드 하나가 실패하면 나머지를 취소하기 때문이다."""
        spec = ROLES[role]
        try:
            data = self._role_data(role) | self._figure_data()
            hard = any(z["difficulty"] == "hard" for z in data["risk_zones"])
            task = fill("review_common", ROLE_NAME=spec["name"], ROLE_SCOPE=spec["scope"], CATEGORIES=spec["categories"],
                        DATA=data_block(data)) + self._guide(data)
            review = self.calls.ask(f"review_{role}", task, RoleReview, self.version, hard=hard)
        except (UsageLimitError, CallCapReached) as exc:
            self.stopped = exc
            return "blocked"
        except Exception as exc:  # noqa: BLE001
            self.save(f"review_{role}_error", {"error": type(exc).__name__, "reason": getattr(exc, "reason", "")})
            return "failed"
        for i, f in enumerate(review.findings, 1):
            f.id = f"{spec['prefix']}{i}"
        self.save(f"review_{role}", review.model_dump())
        return "ok"

    def review_node(self, role):
        def node(state: State):
            self.progress(f"review_{role}")
            return {"reviewers": {role: self.review(role)}}
        return node

    def gate(self, state: State):
        """한도 때문에 막힌 심사위원만 다시 부른다. 그래도 막히면 멈추고, 재개하면 여기서 이어진다."""
        status = dict(state["reviewers"])
        for role in [r for r, s in status.items() if s == "blocked"]:
            status[role] = self.review(role)
        if "blocked" in status.values():
            raise self.stopped or UsageLimitError("LLM 한도 때문에 멈췄습니다. 한도가 풀리면 이어서 실행하세요.")
        if "ok" not in status.values():
            raise LLMError("심사위원이 모두 실패했습니다.", "all_reviewers_failed")
        kept, removed = [], []
        papers = {h["paper_id"] for hits in self.load("literature")["claims"].values() for h in hits}
        for role in ROLES:
            for raw in (self.load(f"review_{role}") or {"findings": []})["findings"] if status.get(role) == "ok" else []:
                f = Finding.model_validate(raw)
                self._ground(f)
                f.literature = [x for x in f.literature if x.paper_id in papers]
                if f.evidence or f.figure_evidence:
                    kept.append(f.model_dump())
                else:
                    removed.append({"id": f.id, "claim": f.claim, "reason": "인용문을 원고에서 찾지 못함"})
        self.save("candidates", kept)
        self.save("removed_quotes", removed)
        return {"reviewers": status}

    def _claims_for_check(self, findings):
        rows = []
        for f in findings:
            row = {"id": f["id"], "severity": f["severity"], "claim": f["claim"], "evidence": f["evidence"],
                   "fix_proposal": f["fix"]["action"]}
            if f.get("figure_evidence"):
                row["figure_evidence"] = f["figure_evidence"]
            if f["absence_terms"]:
                found = find_terms(f["absence_terms"], self.m.pages, per_term=2)
                row["absence_search"] = {"pages_searched": found["pages_searched"], "hits": found["hits"][:12]}
            rows.append(row)
        return rows

    def verify(self, state: State):
        self.progress("verify")
        found = self.load("candidates")
        # 지적이 없어도 저자가 밝힌 한계가 있으면 지금 풀 수 있는지 본다. 원래 있던 검증 호출 안에서 한다.
        if self.options.get("no_verify") or not (found or self.m.limitations):
            self.save("verdicts", {})
            return {"to_recheck": []}
        data = {"findings": self._claims_for_check(found), "norms": norms_for(self.load("map")["design_types"]),
                "limitations": [i.model_dump(include={"id", "page", "text"}) for i in self.m.limitations]} | self._figure_data()
        task = fill("verify", DATA=data_block(data)) + self._guide(data)
        out = self.calls.ask("verify", task, Verdicts, self.version)
        verdicts = {v.id: self._check_verdict(v.model_dump()) for v in out.verdicts}
        self.save("limitations_review", [x.model_dump() for x in out.limitations])
        self.save("verdicts", verdicts)
        severe = [f["id"] for f in found if verdicts.get(f["id"], {}).get("status") == "partial"
                  and verdicts[f["id"]]["limitation"] != "repeats"
                  and "major" in (f["severity"], verdicts[f["id"]]["severity"])]
        return {"to_recheck": severe}

    def _check_verdict(self, v: dict) -> dict:
        """'원고에 답이 있다'며 물리치려면 그 답이 실제로 원고에 있어야 한다."""
        if v["status"] == "refuted" and v["answer_quote"]:
            page = locate_quote(v["answer_quote"], self.m.pages, v["answer_page"])
            if page is None:
                v |= {"status": "partial", "reason": "반박에 쓴 인용문을 원고에서 찾지 못해 보류. " + v["reason"]}
            else:
                v["answer_page"] = page
        return check_limitation(v, self.m)

    def recheck(self, state: State):
        self.progress("recheck")
        verdicts = self.load("verdicts")
        rows = [r | {"first_check": {k: verdicts[r["id"]][k] for k in ("reason", "answer_page", "answer_quote")}}
                for r in self._claims_for_check([f for f in self.load("candidates") if f["id"] in state["to_recheck"]])]
        data = {"findings": rows} | self._figure_data()
        try:
            out = self.calls.ask("recheck", fill("recheck", DATA=data_block(data)) + self._guide(data), Verdicts,
                                 self.version)
            for v in out.verdicts:
                if v.id in state["to_recheck"]:
                    # 재확인은 한계를 다시 묻지 않는다. 1차에서 확인한 판정을 이어 쓴다
                    kept = {k: verdicts[v.id].get(k) for k in LIMITATION_KEYS}
                    verdicts[v.id] = self._check_verdict(v.model_dump() | kept)
        except (UsageLimitError, CallCapReached):
            raise
        except LLMError as exc:
            self.save("recheck_error", {"reason": exc.reason})
        self.save("verdicts_final", verdicts)
        return {}

    def survivors(self) -> tuple[dict[str, Finding], list[dict], list[dict]]:
        """(남은 지적, 뺀 지적과 이유, 참고로 내린 관행)."""
        verdicts = self.load("verdicts_final") or self.load("verdicts")
        keep, removed, notes = {}, list(self.load("removed_quotes")), []
        for raw in self.load("candidates"):
            f = Finding.model_validate(raw)
            if self.options.get("no_verify"):
                keep[f.id] = f
                continue
            v = verdicts.get(f.id)
            if v is None:
                removed.append({"id": f.id, "claim": f.claim, "reason": "검증 결과가 없음"})
                continue
            f.verification.status, f.verification.reason = v["status"], v["reason"]
            f.norm_check, f.severity = v["norm_check"], v["severity"]
            limitation = v.get("limitation", "none")
            f.contradicts_limitation = f.author_acknowledged = limitation == "contradicts"
            if v["status"] == "refuted" or v["norm_check"] == "out_of_scope":
                removed.append({"id": f.id, "claim": f.claim, "page": v["answer_page"],
                                "reason": ("범위를 넘는 요구. " if v["norm_check"] == "out_of_scope" else "") + v["reason"]})
            elif limitation == "repeats":
                removed.append({"id": f.id, "claim": f.claim, "kind": "author_limitation", "page": v["limitation_page"],
                                "quote": v["limitation_quote"], "reason": "저자가 이미 밝힌 한계와 같은 내용"})
            elif v["norm_check"] == "field_norm":
                notes.append({"id": f.id, "claim": f.claim, "reason": v["reason"]})
            else:
                if v["status"] == "partial" and self.soften_partial:
                    f.severity = "verify" if f.severity == "major" else f.severity
                if v["corrected_claim"]:
                    # 좁힌 주장에 원래 제목을 붙여 두면 제목이 더 세게 말하게 된다
                    f.claim, f.title = v["corrected_claim"], v.get("corrected_title") or ""
                if f.contradicts_limitation:
                    f.claim, f.title = contradiction_claim(v), v.get("corrected_title") or "밝힌 한계를 넘어선 단정"
                    f.evidence = [Evidence(page=n, quote=widen_quote(q, self.m.pages[n])) for n, q in (
                        (v["limitation_page"], v["limitation_quote"]), (v["overclaim_page"], v["overclaim_quote"]))]
                f.severity = figure_stage.cap_severity(f)
                keep[f.id] = f
        return keep, removed, notes

    def edit(self, state: State):
        self.progress("edit")
        keep, _, _ = self.survivors()
        if not keep:
            self.save("edited", {"overall": "검증을 통과한 지적이 없습니다.", "items": [], "reviewer_questions": []})
            return {}
        paper = self.load("map")
        papers = {h["paper_id"]: h for hits in self.load("literature")["claims"].values() for h in hits}
        data = {"summary": paper["summary"], "strengths": paper["strengths"], "findings": [
            {**f.model_dump(include={"id", "category", "severity", "claim", "why_it_matters", "evidence",
                                      "contradicts_limitation"}),
             "action": f.fix.action, "check": f.verification.reason,
             **({"figure_evidence": [e.model_dump() for e in f.figure_evidence]} if f.figure_evidence else {}),
             "literature": [{"paper_id": x.paper_id, "title": papers.get(x.paper_id, {}).get("title"), "relation": x.relation}
                            for x in f.literature]} for f in keep.values()]}
        try:
            out = self.calls.ask("edit", fill("edit", DATA=data_block(data)), Edited, self.version)
            self.save("edited", out.model_dump())
        except (UsageLimitError, CallCapReached):
            raise
        except LLMError as exc:  # 편집이 실패해도 검증된 지적은 보여 준다
            self.save("edited", {"overall": paper["summary"], "items": [], "reviewer_questions": [], "error": exc.reason})
        return {}

    def literature_note(self) -> str:
        return "문헌 검색을 하지 않아 선행연구 누락은 확인하지 못했습니다."

    def extra_unchecked(self) -> list[str]:
        return []

    def extra_report(self) -> dict:
        return {}

    def failed_reviewers(self, state: State) -> list[str]:
        return [f"{ROLES[r]['name']} 관점의 심사가 실패해 빠졌습니다." for r, s in state["reviewers"].items() if s != "ok"]

    def order(self, findings: list[Finding], edited: Edited) -> None:
        if not edited.items:  # 편집 단계가 순서를 정하지 않았으면 중대한 것부터
            findings.sort(key=lambda f: f.severity != "major")

    def finalize(self, state: State):
        self.progress("finalize")
        keep, removed, notes = self.survivors()
        lit = self.load("literature")
        papers = {h["paper_id"]: h for hits in lit["claims"].values() for h in hits}
        edited = Edited.model_validate(self.load("edited"))
        findings, more = merge(edited, keep, self.m, set(papers))
        self.order(findings, edited)
        for i, f in enumerate(findings, 1):
            f.id, f.title = f"F{i}", short_title(f.model_dump())
            f.severity = figure_stage.cap_severity(f)  # 편집이 올렸을 수 있어 마지막에 다시 본다
        cited = {x.paper_id for f in findings for x in f.literature}
        unchecked = self.failed_reviewers(state)
        if lit["status"] != "ok":
            unchecked.append(self.literature_note())
        elif not papers:
            unchecked.append("수집한 문헌 가운데 주제가 가까운 것이 없어 선행연구 누락은 확인하지 못했습니다.")
        figures = self.load("figures")
        if figures is None:
            unchecked.append("그림은 이미지로 보지 않았습니다. 그림 속 수치와 모양은 직접 확인해 주세요.")
        else:
            unchecked += figure_stage.notes(figures)
        if self.load("edited").get("error"):
            unchecked.append("편집 단계가 실패해 지적을 병합하지 않고 그대로 실었습니다.")
        report = {
            "title": self.load("map")["title"], "overall": edited.overall, "summary": self.load("map")["summary"],
            "strengths": self.load("map")["strengths"], "design_types": self.load("map")["design_types"],
            "findings": [f.model_dump() for f in findings], "field_norm_notes": notes, "removed": removed + more,
            "literature": [papers[p] for p in papers if p in cited], "literature_scope": lit.get("scope", ""),
            "reviewer_questions": [q.model_dump() for q in edited.reviewer_questions],
            "not_checked": unchecked + self.extra_unchecked() + self.m.warnings, "hidden_text": [h.model_dump(exclude={"sample"}) for h in self.m.hidden],
            "norms_verified": norms_verified(), "mode": self.mode, "llm_calls": self.calls.used, "prompt_version": self.version,
            "models": [m | {"label": STAGE_LABELS.get(m["stage"], m["stage"]), "cli_label": CLI_LABELS[m["cli"]]}
                       for m in self.calls.models()]}
        report |= self.extra_report()
        if self.load("limitations_review") is not None:
            report["solvable_limitations"] = solvable_limitations(self.load("limitations_review"), self.m)
        self.save("report", report)
        return {"done": True}


def build_graph(r: Reviewer, checkpointer=None):
    g = StateGraph(State)
    for name in ("analyze", "retrieve", "figures", "gate", "verify", "recheck", "edit", "finalize"):
        g.add_node(name, getattr(r, name))
    g.add_edge(START, "analyze")
    g.add_edge("analyze", "retrieve")
    g.add_edge("retrieve", "figures")
    for role in ROLES:
        g.add_node(f"review_{role}", r.review_node(role))
        g.add_edge("figures", f"review_{role}")
    g.add_edge([f"review_{role}" for role in ROLES], "gate")
    g.add_edge("gate", "verify")
    g.add_conditional_edges("verify", lambda s: "recheck" if s.get("to_recheck") else "edit", ["recheck", "edit"])
    g.add_edge("recheck", "edit")
    g.add_edge("edit", "finalize")
    g.add_edge("finalize", END)
    return g.compile(checkpointer=checkpointer)


def run_review(manuscript: Manuscript, run_dir: Path, backend, *, run: str = "", retriever=None,
               options: Options | None = None, progress=None, stages: dict | None = None,
               pdf: Path | None = None) -> dict:
    """한 편을 끝까지 실행한다. 같은 run_dir로 다시 부르면 멈춘 곳부터 이어진다."""
    run_dir = Path(run_dir)
    run_dir.mkdir(parents=True, exist_ok=True)
    run = run or run_dir.name
    write_json(run_dir / "manuscript.json", manuscript.model_dump())
    with PaperContext(system_text(manuscript.pages)) as context, \
            closing(sqlite3.connect(run_dir / "checkpoint.sqlite", check_same_thread=False)) as db:
        # 그림 읽기가 있으면 그 호출 1회만큼 상한이 크다
        cap = CALLS_PER_PAPER if pdf else CALLS_PER_PAPER - 1
        calls = PaperCalls(backend, context, run_dir, run, cap=cap, stages=stages)
        reviewer = Reviewer(manuscript, run_dir, calls, retriever, options, progress, pdf)
        graph = build_graph(reviewer, SqliteSaver(db))
        config = {"configurable": {"thread_id": run}, "max_concurrency": 3}
        state = graph.get_state(config)
        if state.values.get("done"):
            return read_json(run_dir / "report.json")
        graph.invoke(None if state.next else {"run_id": run, "reviewers": {}}, config)
    return read_json(run_dir / "report.json")
