"""비교군 E: A(단일 호출)의 저장된 지적에 v3의 검증 1회만 붙인다. A는 다시 부르지 않는다. 논문당 LLM 1회."""
import argparse
import json
import sys

from paper_agent.graph.build import Reviewer
from paper_agent.graph.calls import PaperCalls, write_json
from paper_agent.graph.finalize import clean_evidence
from paper_agent.graph.schemas import PaperMap
from paper_agent.ingest.build import from_pages
from paper_agent.llm.claude_cli import ClaudeCli, PaperContext
from paper_agent.llm.context import system_text
from paper_agent.paths import work_dir
from paper_agent.schema import Finding, to_observation

from .dataset import build_case, dev_papers
from .pinned import STAGES


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--clean", action="store_true")
    ap.add_argument("--run", action="store_true")
    args = ap.parse_args()
    papers = dev_papers()
    print(f"예상 호출 {len(papers)}회(형식 수리 시 최대 {2 * len(papers)}회)")
    if not args.run:
        return
    cli = ClaudeCli()
    for p in papers:
        name = p["id"] + ("_clean" if args.clean else "")
        out = work_dir() / "results" / "E" / name
        manuscript = from_pages(json.loads((build_case(p, args.clean) / "pages.json").read_text(encoding="utf-8")))
        review = json.loads((work_dir() / "results" / "A" / name / "review.json").read_text(encoding="utf-8"))
        kept, removed = [], []
        for i, raw in enumerate(review["findings"], 1):
            f = Finding.model_validate(raw | {"id": f"A{i}"})
            f.evidence = clean_evidence(f, manuscript.pages)
            if f.evidence:
                kept.append(f.model_dump())
            else:
                removed.append({"id": f.id, "claim": f.claim, "reason": "인용문을 원고에서 찾지 못함"})
        write_json(out / "candidates.json", kept)
        write_json(out / "removed_quotes.json", removed)
        # 설계 유형은 원고 분석 대신 개발용 목록의 값을 쓴다
        write_json(out / "map.json", PaperMap(design_types=[p["design"]]).model_dump())
        with PaperContext(system_text(manuscript.pages)) as context:
            reviewer = Reviewer(manuscript, out, PaperCalls(cli, context, out, f"E/{name}", cap=2, stages=STAGES))
            reviewer.verify({})
        survivors, dropped, notes = reviewer.survivors()
        write_json(out / "observations.json", [to_observation(f) for f in survivors.values()])
        write_json(out / "dropped.json", {"removed": dropped, "field_norm": notes})
        verdicts = json.loads((out / "verdicts.json").read_text(encoding="utf-8")).values()
        print(name, "A의 지적", len(review["findings"]), "남음", len(survivors), "판정",
              {k: sum(v["status"] == k for v in verdicts) for k in ("supported", "partial", "refuted")}, flush=True)
        for x in dropped + notes:
            print("  뺌", x["id"], x["claim"][:110], "|", x["reason"][:200], flush=True)


if __name__ == "__main__":
    main()
