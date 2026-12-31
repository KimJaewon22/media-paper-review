"""통합 검토의 비교군 a~d. 개발용 공개 논문 3편의 주입본만 쓴다. 비교군마다 논문당 LLM 1회(형식 수리 시 1회 더).

  a: 새 기본 심사 1회
  b: a의 저장된 답 + 갈림길이 첫째로 고른 전문가 1명(고른 전문가가 없으면 방법·통계)
  c: a의 저장된 답 + 기본 심사를 새로 한 번 더. b와 호출 수가 같은 비교
  d: 고른 구성의 전체 흐름(갈림길, 검증, 보고서). a와 b의 저장된 답을 이어 쓴다. --with-expert로 켠 전문가 가운데 최대 1명을 부른다

a, b, c는 A를 채점할 때처럼 인용을 거르기 전의 지적을 채점하고, d는 최종 보고서를 채점한다.
예상 호출 수를 먼저 출력하고 --run이 있을 때만 부른다. 호출은 원래 폴더의 장부에 이어서 센다.
저장돼 있어야 할 단계를 새로 부르려 하면 호출하지 않고 멈춘다. 끝난 논문은 다시 부르지 않는다.
"""
import argparse
import json
import shutil
import sqlite3
import sys
from contextlib import closing, contextmanager
from difflib import SequenceMatcher
from pathlib import Path

from paper_agent.checks.quotes import squash
from paper_agent.graph.calls import UnifiedCalls, read_json, write_json
from paper_agent.graph.unified import EXPERTS, UnifiedReviewer, run_unified
from paper_agent.ingest.build import from_pages
from paper_agent.llm.base import LLMError
from paper_agent.llm.claude_cli import ClaudeCli, PaperContext
from paper_agent.llm.context import system_text
from paper_agent.llm.ledger import CallCapReached, Ledger
from paper_agent.paths import work_dir
from paper_agent.schema import Finding, to_observation
from paper_agent.settings import OPUS, UNIFIED_CALLS_PER_PAPER, Stage

from .dataset import build_case, dev_papers
from .faultbench.score import candidates, score
from .pinned import STAGES as PINNED

STAGES = PINNED | {
    "base": Stage("claude", OPUS, "high"),
    "expert_methods": Stage("claude", OPUS, "high"),
    "expert_theory": Stage("claude", OPUS, "high"),
    "unified.verify": Stage("claude", OPUS, "medium"),
}
ARMS = ("a", "b", "c", "d")
BEFORE = 135  # 이 측정을 시작하기 전의 누계. 이보다 적으면 다른 장부다
STOP = 150


class NotCached(BaseException):
    """저장돼 있어야 할 단계를 새로 부르려 했다. 단계 안의 except Exception에 삼켜지지 않게 BaseException으로 둔다."""


class Only:
    """이 비교군에서 새로 불러도 되는 단계만 통과시킨다."""
    name = "only"

    def __init__(self, backend, stages):
        self.backend, self.stages = backend, {*stages, "repair"}

    def _check(self, stage):
        if stage not in self.stages:
            raise NotCached(f"'{stage}' 단계는 저장된 답을 써야 하는데 답이 없습니다. 호출하지 않고 멈춥니다.")

    def ask(self, context, task, *, stage, **kw):
        self._check(stage)
        return self.backend.ask(context, task, stage=stage, **kw)

    def ask_plain(self, task, *, stage, **kw):
        self._check(stage)
        return self.backend.ask_plain(task, stage=stage, **kw)


def eval_calls(path: Path) -> int:
    """장부를 읽기만 한다. 없는 장부를 만들지 않는다."""
    if not Path(path).is_file():
        raise SystemExit(f"장부가 없습니다: {path}")
    with closing(sqlite3.connect(f"{Path(path).resolve().as_uri()}?mode=ro", uri=True)) as db:
        return db.execute("SELECT COUNT(*) FROM calls WHERE scope='eval'").fetchone()[0]


def folder(arm: str, paper: str) -> Path:
    return work_dir() / "results" / f"U_{arm}" / paper


def finished(arm: str, paper: str) -> bool:
    return (folder(arm, paper) / "observations.json").exists()


def manuscript(paper: dict):
    return from_pages(json.loads((build_case(paper) / "pages.json").read_text(encoding="utf-8")))


def seed(source: Path, target: Path, stage: str) -> None:
    """다른 비교군의 저장된 답을 가져온다. 호출 수는 가져오지 않는다."""
    (target / "llm").mkdir(parents=True, exist_ok=True)
    for path in (source / "llm").glob(f"{stage}-*.json"):
        if not path.name.endswith(".raw.json"):
            shutil.copy2(path, target / "llm" / path.name)


def seed_literature(paper: str, arm: str) -> None:
    """a의 검색 결과를 그대로 쓴다. 다시 찾아 점수가 조금이라도 달라지면 저장된 답을 쓸 수 없다."""
    folder(arm, paper).mkdir(parents=True, exist_ok=True)
    shutil.copy2(folder("a", paper) / "literature.json", folder(arm, paper) / "literature.json")


@contextmanager
def reviewer(arm, paper, backend, retriever=None, fallback=""):
    m, out = manuscript(paper), folder(arm, paper["id"])
    with PaperContext(system_text(m.pages)) as context:
        calls = UnifiedCalls(backend, context, out, f"U_{arm}/{paper['id']}", cap=UNIFIED_CALLS_PER_PAPER - 1,
                             last_stage="verify", mode="unified", stages=STAGES)
        yield UnifiedReviewer(m, out, calls, retriever, max_experts=1, experts=tuple(EXPERTS), fallback=fallback)


def raw(arm: str, paper: str, name: str = "base") -> list[dict]:
    return read_json(folder(arm, paper) / f"{name}.json")["findings"]


def observed(rows: list[dict]) -> list[dict]:
    return [to_observation(Finding.model_validate(r)) for r in rows]


def base_once(r: UnifiedReviewer) -> None:
    r.retrieve({})
    status = r.load("literature")["status"]
    if status != "ok":
        raise SystemExit(f"문헌 검색이 되지 않아 부르지 않습니다({status}).")
    r.base({})


def run_a(p, backend, retriever):
    with reviewer("a", p, Only(backend, ["base"]), retriever) as r:
        base_once(r)
    return observed(raw("a", p["id"]))


def run_b(p, backend, _):
    seed_literature(p["id"], "b")
    seed(folder("a", p["id"]), folder("b", p["id"]), "base")
    with reviewer("b", p, Only(backend, [f"expert_{n}" for n in EXPERTS]), fallback="methods") as r:
        base_once(r)
        name = r.route({})["route"][0]
        print("  ", p["id"], "전문가:", json.dumps(r.load("routing"), ensure_ascii=False), flush=True)
        status = r.consult(name)
        if status == "blocked":
            raise r.stopped
        if status != "ok":
            raise SystemExit(f"{p['id']}: 전문가가 실패했습니다({r.load(f'expert_{name}_error')}). 다시 돌리면 1회를 더 씁니다.")
    return observed(raw("a", p["id"]) + raw("b", p["id"], f"expert_{name}"))


def run_c(p, backend, _):
    seed_literature(p["id"], "c")
    with reviewer("c", p, Only(backend, ["base"])) as r:
        base_once(r)
    again = [f | {"id": "C" + f["id"][1:]} for f in raw("c", p["id"])]
    return observed(raw("a", p["id"]) + again)


def run_d(p, backend, _, experts=()):
    out = folder("d", p["id"])
    config, wanted = read_json(out / "config.json"), {"experts": sorted(experts)}
    if config is not None and config != wanted:
        raise SystemExit(f"{out}에 다른 구성의 결과가 있습니다: {config}")
    seed_literature(p["id"], "d")
    seed(folder("a", p["id"]), out, "base")
    for name in experts:
        seed(folder("b", p["id"]), out, f"expert_{name}")
    write_json(out / "config.json", wanted)
    report = run_unified(manuscript(p), out, Only(backend, ["verify"]), run=f"U_d/{p['id']}", stages=STAGES,
                         experts=experts, max_experts=1)
    print("  ", p["id"], "갈림길", json.dumps(report["routing"], ensure_ascii=False), "뺀 것", len(report["removed"]),
          "관행", len(report["field_norm_notes"]), flush=True)
    return observed(report["findings"])


RUN = {"a": run_a, "b": run_b, "c": run_c, "d": run_d}


# 집계 -----------------------------------------------------------------
def spent(ledger: Path, run: str) -> tuple[int, float]:
    with closing(sqlite3.connect(f"{Path(ledger).resolve().as_uri()}?mode=ro", uri=True)) as db:
        calls, seconds = db.execute("SELECT COUNT(*), COALESCE(SUM(seconds), 0) FROM calls WHERE run=?", (run,)).fetchone()
    return calls, seconds


def runs_of(arm: str, paper: str) -> list[str]:
    """그 비교군을 처음부터 돌렸을 때 드는 호출. b와 c에는 a가, d에는 실제로 쓴 전문가까지 들어간다."""
    if arm == "A":
        return [f"A/{paper}"]
    runs = [f"U_a/{paper}"] + ([f"U_{arm}/{paper}"] if arm != "a" else [])
    if arm == "d" and (read_json(folder("d", paper) / "routing.json") or {}).get("picked"):
        runs.append(f"U_b/{paper}")
    return runs


def row(arm: str, paper: dict, ledger: Path) -> dict | None:
    path = (work_dir() / "results" / "A" / paper["id"] if arm == "A" else folder(arm, paper["id"])) / "observations.json"
    if not path.exists():
        return None
    obs, key = read_json(path), read_json(build_case(paper) / "answer_key.json")
    result, maybe = score(obs, key), candidates(obs, key)
    used = [spent(ledger, run) for run in runs_of(arm, paper["id"])]
    strict = result["overall"]["detected"]
    return {"paper": paper["id"], "injected": result["overall"]["injected"], "strict": strict,
            "upper": strict + len({(c["type"], c["page"]) for c in maybe}), "findings": len(obs),
            "severity": {k: sum(o["severity"] == k for o in obs) for k in ("major", "minor", "verify")},
            "calls": sum(c for c, _ in used), "seconds": round(sum(s for _, s in used)),
            "hits": sorted((r["type"], r["page"]) for r in result["per_injection"] if r["detected"])}


def same_finding(x: dict, y: dict) -> bool:
    """같은 쪽에서 같은 문장을 인용했거나 주장이 거의 같으면 같은 지적으로 본다. 어림값이다."""
    if set(x["pages"]) & set(y["pages"]):
        quotes = [[squash(q) for q in o["evidence_quote"].split(" / ") if len(squash(q)) >= 12] for o in (x, y)]
        if any(a in b or b in a for a in quotes[0] for b in quotes[1]):
            return True
    return SequenceMatcher(None, x["claim"], y["claim"]).ratio() >= 0.6


def summary(papers: list[dict], ledger: Path) -> dict:
    out = {arm: rows for arm in ("A", *ARMS) if (rows := [r for p in papers if (r := row(arm, p, ledger))])}
    print("\n| 비교군 | 논문 | 주입 | 엄격 적중 | 후보 포함 상한 | 지적 수 | 중대/보통/확인 | 호출 | 초 |")
    print("|---|---|---:|---:|---:|---:|---|---:|---:|")
    for arm, rows in out.items():
        name = "A(저장된 결과)" if arm == "A" else arm
        for r in rows:
            print(f"| {name} | {r['paper']} | {r['injected']} | {r['strict']} | {r['upper']} | {r['findings']} | "
                  f"{'/'.join(map(str, r['severity'].values()))} | {r['calls']} | {r['seconds']} |")
        total = {k: sum(r[k] for r in rows) for k in ("injected", "strict", "upper", "findings", "calls", "seconds")}
        print(f"| **{name}** | 합계 {len(rows)}편 | {total['injected']} | **{total['strict']}** | {total['upper']} | "
              f"{total['findings']} | | {total['calls']} | {total['seconds']} |")
    base = {r["paper"]: set(r["hits"]) for r in out.get("a", [])}
    for arm in ("b", "c", "d"):
        for r in out.get(arm, []):
            gained, lost = set(r["hits"]) - base.get(r["paper"], set()), base.get(r["paper"], set()) - set(r["hits"])
            print(f"{arm} {r['paper']}: a보다 새로 맞힌 것 {sorted(gained)}, 잃은 것 {sorted(lost)}")
    for r in out.get("c", []):
        first, again = observed(raw("a", r["paper"])), observed(raw("c", r["paper"]))
        key = read_json(build_case(next(p for p in papers if p["id"] == r["paper"])) / "answer_key.json")
        alone = {(x["type"], x["page"]) for x in score(again, key)["per_injection"] if x["detected"]}
        shared = sum(any(same_finding(x, y) for y in again) for x in first)
        print(f"실행 편차 {r['paper']}: 적중 a만 {sorted(base[r['paper']] - alone)}, 둘 다 {sorted(base[r['paper']] & alone)}, "
              f"둘째만 {sorted(alone - base[r['paper']])} / 지적 {len(first)}개 중 둘째에도 있는 것 약 {shared}개(둘째 {len(again)}개)")
    return out


def main(argv=None, make_backend=ClaudeCli, get_retriever=None) -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--arm", choices=ARMS, help="없으면 지금까지의 결과만 집계한다")
    ap.add_argument("--ledger", type=Path, required=True, help="원래 폴더의 .work/ledger.sqlite")
    ap.add_argument("--papers", nargs="*", default=[])
    ap.add_argument("--with-expert", nargs="*", choices=tuple(EXPERTS), help="d에서 켤 전문가. 이름을 안 적으면 둘 다 켠다")
    ap.add_argument("--run", action="store_true")
    args = ap.parse_args(argv)
    experts = () if args.with_expert is None else tuple(args.with_expert or EXPERTS)
    papers = [p for p in dev_papers() if not args.papers or p["id"] in args.papers]
    used = eval_calls(args.ledger)
    print(f"평가 누계 {used}회 / {STOP}회")
    if used < BEFORE:
        raise SystemExit(f"누계가 {BEFORE}회보다 적습니다. 원래 폴더의 장부가 아닙니다.")
    if args.arm:
        todo = [p for p in papers if not finished(args.arm, p["id"])]
        print(f"{args.arm}: 예상 호출 {len(todo)}회(형식 수리 시 최대 {2 * len(todo)}회), 이미 끝난 논문 {len(papers) - len(todo)}편")
        if not args.run:
            return
        if used + len(todo) > STOP:
            raise SystemExit(f"이 비교군을 돌리면 {STOP}회를 넘습니다. 부르지 않습니다.")
        needs = {"b": "a", "c": "a", "d": "b" if experts else "a"}.get(args.arm)
        missing = [p["id"] for p in todo if needs and not finished(needs, p["id"])]
        if missing:
            raise SystemExit(f"{needs}를 먼저 끝내야 합니다: {', '.join(missing)}")
        retriever = None
        if args.arm == "a" and todo:
            if get_retriever is None:
                from paper_agent.rag.retriever import load_retriever as get_retriever
            retriever = get_retriever()
            if retriever is None:
                raise SystemExit("문헌 색인을 열 수 없어 부르지 않습니다.")
        ledger = Ledger(args.ledger, cap=STOP, scope="eval")
        for p in todo:
            extra = {"experts": experts} if args.arm == "d" else {}
            try:
                obs = RUN[args.arm](p, make_backend(ledger), retriever, **extra)
            except NotCached as exc:
                raise SystemExit(f"{p['id']}: {exc}") from exc
            except (LLMError, CallCapReached) as exc:
                raise SystemExit(f"{p['id']}: {exc} 같은 명령으로 이어서 돌립니다. 누계 {ledger.total()}회") from exc
            write_json(folder(args.arm, p["id"]) / "observations.json", obs)
            print(args.arm, p["id"], "지적", len(obs), "누계", ledger.total(), flush=True)
    summary(papers, args.ledger)


if __name__ == "__main__":
    main()
