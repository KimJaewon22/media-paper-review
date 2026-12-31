"""비교군 A: 전문 + 잘 쓴 프롬프트 하나. 논문당 1회(형식 수리 시 2회). 끝난 논문은 다시 부르지 않는다."""
import argparse
import hashlib
import json
import sys

from paper_agent.llm.base import parse_or_repair
from paper_agent.llm.claude_cli import ClaudeCli, PaperContext
from paper_agent.llm.context import load_prompt, system_text
from paper_agent.paths import work_dir
from paper_agent.schema import SingleReview, to_observation

from .dataset import build_case, dev_papers
from .pinned import PAPER_MODEL, REPAIR_MODEL, SINGLE_EFFORT


class PinnedRepair:
    """형식 수리도 평가 당시의 모델로 한다."""

    def __init__(self, cli):
        self.cli = cli

    def ask_plain(self, task, **kw):
        return self.cli.ask_plain(task, model=REPAIR_MODEL, **kw)


def run_one(cli, case, name):
    out = work_dir() / "results" / "A" / name
    if (out / "observations.json").exists():
        return
    out.mkdir(parents=True, exist_ok=True)
    pages = json.loads((case / "pages.json").read_text(encoding="utf-8"))
    prompt = load_prompt("single")
    version = hashlib.sha256((load_prompt("system") + prompt).encode()).hexdigest()[:8]
    with PaperContext(system_text(pages)) as ctx:
        reply = cli.ask(ctx, prompt, stage="single", effort=SINGLE_EFFORT, model=PAPER_MODEL, run=f"A/{name}", prompt_version=version)
    (out / "raw.json").write_text(reply.text, encoding="utf-8")
    review, _ = parse_or_repair(PinnedRepair(cli), reply, SingleReview, run=f"A/{name}")
    (out / "review.json").write_text(review.model_dump_json(indent=1), encoding="utf-8")
    (out / "observations.json").write_text(json.dumps([to_observation(f) for f in review.findings], ensure_ascii=False,
                                                      indent=1), encoding="utf-8")
    print(name, len(review.findings), "지적", reply.usage, round(reply.seconds), "초", flush=True)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--clean", action="store_true", help="오류를 넣지 않은 원본")
    ap.add_argument("--run", action="store_true")
    args = ap.parse_args()
    papers = dev_papers()
    print(f"예상 호출: {len(papers)}회(형식 수리 시 최대 {2 * len(papers)}회)")
    if args.run:
        cli = ClaudeCli()
        for p in papers:
            run_one(cli, build_case(p, args.clean), p["id"] + ("_clean" if args.clean else ""))


if __name__ == "__main__":
    main()
