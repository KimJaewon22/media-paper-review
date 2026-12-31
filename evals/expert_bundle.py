"""전문가 평가용 묶음. A와 C의 원본 보고서를 같은 서식으로 바꾸고 이름을 가려 무작위로 놓는다. LLM 0회.

비교군을 알 수 있는 answer_key.json은 평가자에게 보내지 않는다.
"""
import argparse
import json
import random
import sys

from paper_agent.paths import work_dir

from .dataset import dev_papers

QUESTIONS = ("정확성(1~5): 지적이 맞는가", "구체성(1~5): 어디를 어떻게 고칠지 알 수 있는가",
             "유용성(1~5): 투고 전에 실제로 도움이 되는가", "놓친 문제: 빠진 중요한 문제를 적어 주세요")
SEVERITY = {"major": "중대", "minor": "보통", "verify": "확인 필요"}


def section(name: str, observations: list[dict]) -> str:
    lines = [f"## 보고서 {name}", ""]
    for i, o in enumerate(observations, 1):
        pages = ", ".join(map(str, o["pages"]))
        lines += [f"**{i}. [{SEVERITY.get(o['severity'], o['severity'])}] {o['claim']}** ({pages}쪽)", "",
                  f"- 이유: {o['impact']}", f"- 고치는 방법: {o['action']}", ""]
    return "\n".join(lines + ["### 평가", *(f"- {q}: " for q in QUESTIONS), ""])


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--c", default="C_r2")
    ap.add_argument("--seed", type=int, default=20261222)
    args = ap.parse_args()
    rng, key, out = random.Random(args.seed), {}, work_dir() / "expert"
    out.mkdir(exist_ok=True)
    for p in dev_papers():
        paths = {arm: work_dir() / "results" / arm / f"{p['id']}_clean" / "observations.json" for arm in ("A", args.c)}
        if not all(x.exists() for x in paths.values()):
            print(p["id"], "건너뜀: 원본 결과가 없음")
            continue
        arms = list(paths)
        rng.shuffle(arms)
        key[p["id"]] = dict(zip("가나", arms, strict=True))
        body = [section(name, json.loads(paths[arm].read_text(encoding="utf-8"))) for name, arm in key[p["id"]].items()]
        (out / f"{p['id']}.md").write_text(
            f"# 평가지\n\n대상 논문: https://doi.org/{p['doi']}\n\n논문을 먼저 읽고 두 보고서를 평가해 주세요. "
            "길이가 아니라 내용을 봐 주세요.\n\n" + "\n".join(body) + "\n## 전체 선호\n\n가 / 나 / 비슷함, 이유: \n", encoding="utf-8")
        print(p["id"], "완료")
    (out / "answer_key.json").write_text(json.dumps(key, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
