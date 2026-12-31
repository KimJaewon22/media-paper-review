"""일부러 만든 틀린 지적을 검증 단계가 거르는지 본다. 논문당 LLM 1회."""
import argparse
import json
import re
import sys
from pathlib import Path

from paper_agent.graph.build import Reviewer
from paper_agent.graph.calls import PaperCalls, write_json
from paper_agent.ingest.build import from_pages
from paper_agent.llm.claude_cli import ClaudeCli, PaperContext
from paper_agent.llm.context import system_text
from paper_agent.paths import work_dir
from paper_agent.schema import Evidence, Finding

from .dataset import build_case, dev_papers
from .pinned import STAGES


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", action="store_true")
    args = ap.parse_args()
    planted = json.loads((Path(__file__).parent / "planted_findings.json").read_text(encoding="utf-8"))
    papers = [p for p in dev_papers() if p["id"] in planted]
    print(f"예상 호출 {len(papers)}회(형식 수리 시 최대 {2 * len(papers)}회)")
    if not args.run:
        return
    for p in papers:
        out = work_dir() / "verifier_check" / "planted" / p["id"]
        manuscript = from_pages(json.loads((build_case(p, True) / "pages.json").read_text(encoding="utf-8")))
        rows = []
        for item in planted[p["id"]]:
            page, quote = next((n, m.group(0).strip()) for n, t in manuscript.pages.items() if n > 1
                               for m in [re.search(rf"[^.\n]*{re.escape(item['evidence_hint'])}[^.\n]*", t)] if m)
            rows.append(Finding(id=item["id"], category="design", severity=item["severity"], claim=item["claim"],
                                evidence=[Evidence(page=page, quote=quote)], absence_terms=item["absence_terms"]).model_dump())
        source = work_dir() / "results" / "C" / p["id"]
        real = json.loads((source / "candidates.json").read_text(encoding="utf-8"))[:5]  # 진짜 지적과 섞는다
        write_json(out / "candidates.json", [x for pair in zip(real, rows, strict=False) for x in pair])
        write_json(out / "map.json", json.loads((source / "map.json").read_text(encoding="utf-8")))
        with PaperContext(system_text(manuscript.pages)) as context:
            Reviewer(manuscript, out, PaperCalls(ClaudeCli(), context, out, f"planted/{p['id']}", cap=2, stages=STAGES)).verify({})
        verdicts = json.loads((out / "verdicts.json").read_text(encoding="utf-8"))
        expect = {x["id"]: x["expect"] for x in planted[p["id"]]}
        for i, v in verdicts.items():
            print(i, "| 기대", expect.get(i, "(진짜 지적)"), "| 결과", v["status"], v["norm_check"], v["severity"], "|", v["reason"][:160])


if __name__ == "__main__":
    main()
