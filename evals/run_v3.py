"""비교군 C(v3)와 제거 실험 D1(문헌 없음), D2(검증 없음). 같은 이름으로 다시 부르면 이어서 실행한다."""
import argparse
import json
import sys
import time

from paper_agent.graph.build import run_review
from paper_agent.graph.calls import write_json
from paper_agent.ingest.build import from_pages
from paper_agent.ingest.pdf import read_pdf
from paper_agent.llm.claude_cli import ClaudeCli
from paper_agent.paths import work_dir
from paper_agent.schema import Finding, to_observation

from .dataset import build_case, dev_papers, open_dev_file
from .pinned import CALLS_PER_PAPER, STAGES

OPTIONS = {"C": {}, "D1": {"no_rag": True}, "D2": {"no_verify": True}}


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--arm", choices=tuple(OPTIONS), default="C")
    ap.add_argument("--tag", default="", help="개선 반복을 구분하는 이름(예: r2 → C_r2)")
    ap.add_argument("--papers", nargs="*", default=[])
    ap.add_argument("--clean", action="store_true")
    ap.add_argument("--run", action="store_true")
    args = ap.parse_args()
    papers = [p for p in dev_papers() if not args.papers or p["id"] in args.papers]
    arm = args.arm + (f"_{args.tag}" if args.tag else "")
    print(f"{arm}: 예상 호출 {6 * len(papers)}~{7 * len(papers)}회, 상한 {CALLS_PER_PAPER * len(papers)}회")
    if not args.run:
        return
    retriever = None
    if args.arm != "D1":
        from paper_agent.rag.retriever import load_retriever
        retriever = load_retriever()
        print("문헌 검색:", f"{len(retriever.records)}편" if retriever else "사용 불가")
    cli = ClaudeCli()
    for p in papers:
        name = p["id"] + ("_clean" if args.clean else "")
        out = work_dir() / "results" / arm / name
        case = build_case(p, args.clean)
        pages = json.loads((case / "pages.json").read_text(encoding="utf-8"))
        # 표는 원본 PDF에서 뽑는다. 주입본의 표와 다를 수 있어 오류가 없는 원본 검토에서만 넘긴다.
        tables = read_pdf(open_dev_file(work_dir() / "papers" / p["file"]))[1] if args.clean else []
        started = time.time()
        report = run_review(from_pages(pages, tables=tables), out, cli, run=f"{arm}/{name}", retriever=retriever,
                            options=OPTIONS[args.arm], stages=STAGES, progress=lambda s, n=name: print(n, s, flush=True))
        write_json(out / "observations.json", [to_observation(Finding.model_validate(f)) for f in report["findings"]])
        print(name, "지적", len(report["findings"]), "뺀 것", len(report["removed"]), "호출", report["llm_calls"],
              round(time.time() - started), "초", flush=True)
    print("캐시 경고:", cli.guard.warnings)


if __name__ == "__main__":
    main()
