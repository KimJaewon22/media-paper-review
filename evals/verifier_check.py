"""검증 단계가 틀린 지적을 실제로 물리치는지 본다. 논문당 LLM 1회.

주입본에서 나온 지적을 오류가 없는 원문에 대고 다시 검증한다. 주입한 오류를 가리킨 지적(--targets)은 원문에서는 틀린 지적이 된다.
"""
import argparse
import json
import sys

from paper_agent.graph.build import Reviewer
from paper_agent.graph.calls import PaperCalls, write_json
from paper_agent.ingest.build import from_pages
from paper_agent.llm.claude_cli import ClaudeCli, PaperContext
from paper_agent.llm.context import system_text
from paper_agent.paths import work_dir

from .dataset import build_case, dev_papers
from .pinned import STAGES


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--arm", default="C")
    ap.add_argument("--tag", default="v1")
    ap.add_argument("--targets", nargs="+", required=True, help="논문:지적ID,지적ID")
    ap.add_argument("--run", action="store_true")
    args = ap.parse_args()
    targets = {t.split(":")[0]: t.split(":")[1].split(",") for t in args.targets}
    print(f"예상 호출 {len(targets)}회(형식 수리 시 최대 {2 * len(targets)}회)")
    if not args.run:
        return
    cli = ClaudeCli()
    for p in (p for p in dev_papers() if p["id"] in targets):
        source = work_dir() / "results" / args.arm / p["id"]
        out = work_dir() / "verifier_check" / args.tag / p["id"]
        pages = json.loads((build_case(p, True) / "pages.json").read_text(encoding="utf-8"))
        manuscript = from_pages(pages)
        for name in ("map", "candidates"):
            write_json(out / f"{name}.json", json.loads((source / f"{name}.json").read_text(encoding="utf-8")))
        with PaperContext(system_text(manuscript.pages)) as context:
            calls = PaperCalls(cli, context, out, f"verifier_{args.tag}/{p['id']}", cap=2, stages=STAGES)
            Reviewer(manuscript, out, calls).verify({})
        verdicts = json.loads((out / "verdicts.json").read_text(encoding="utf-8"))
        for i, v in verdicts.items():
            if i in targets[p["id"]] or v["status"] != "supported":
                print(p["id"], i, "대상" if i in targets[p["id"]] else "그 밖", v["status"], v["severity"], "|", v["reason"][:220])


if __name__ == "__main__":
    main()
