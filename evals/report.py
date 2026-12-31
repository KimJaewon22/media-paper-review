"""비교군별 재현율, 비용, 논문 단위 부트스트랩 구간. LLM 0회."""
import argparse
import csv
import json
import random
import sys

from paper_agent.llm.ledger import Ledger
from paper_agent.paths import work_dir

from .dataset import build_case, dev_papers
from .faultbench.score import candidates, score


def bootstrap(per_paper: list[tuple[int, int]], n=5000, seed=7) -> tuple[float, float] | None:
    """논문을 다시 뽑아 구한 재현율의 95% 구간."""
    if len(per_paper) < 2:
        return None
    rng, values = random.Random(seed), []
    for _ in range(n):
        pick = rng.choices(per_paper, k=len(per_paper))
        values.append(sum(h for h, _ in pick) / max(1, sum(t for _, t in pick)))
    values.sort()
    return round(values[int(n * .025)], 3), round(values[int(n * .975)], 3)


def tokens(arm: str, paper: str) -> dict:
    if arm == "B":
        path = work_dir() / "results" / "B" / paper / "meta.json"
        if not path.exists():
            return {}
        meta = json.loads(path.read_text(encoding="utf-8"))
        u = [x["usage"] or {} for x in meta["usage"]]
        return {"calls": meta["calls"], "input": sum(x.get("input_tokens", 0) for x in u),
                "write": sum(x.get("cache_creation_input_tokens", 0) for x in u),
                "read": sum(x.get("cache_read_input_tokens", 0) for x in u),
                "output": sum(x.get("output_tokens", 0) for x in u), "cost": sum(x["cost"] or 0 for x in meta["usage"]),
                "seconds": meta["seconds"]}
    rows = [r for r in Ledger().rows(f"{arm}/{paper}") if r["run"] == f"{arm}/{paper}"]
    if not rows:
        return {}
    wall = max(r["started"] + (r["seconds"] or 0) for r in rows) - min(r["started"] for r in rows)
    return {"calls": len(rows), "input": sum(r["input_tokens"] or 0 for r in rows),
            "write": sum((r["cache_write_5m"] or 0) + (r["cache_write_1h"] or 0) for r in rows),
            "read": sum(r["cache_read"] or 0 for r in rows), "output": sum(r["output_tokens"] or 0 for r in rows),
            "cost": sum(r["cost_usd"] or 0 for r in rows), "seconds": wall}


def evaluate(arms: list[str]) -> dict:
    result, to_judge = {}, []
    for arm in arms:
        rows = []
        for p in dev_papers():
            path = work_dir() / "results" / arm / p["id"] / "observations.json"
            if not path.exists():
                continue
            obs = json.loads(path.read_text(encoding="utf-8"))
            key = json.loads((build_case(p) / "answer_key.json").read_text(encoding="utf-8"))
            s = score(obs, key)
            cand = candidates(obs, key)
            count = len(obs if isinstance(obs, list) else obs.get("observations", []))
            to_judge += [{"arm": arm, "paper": p["id"], **c, "human_verdict(hit/miss)": ""} for c in cand]
            rows.append({"paper": p["id"], "injected": s["overall"]["injected"], "strict": s["overall"]["detected"],
                         "upper": s["overall"]["detected"] + len({(c["type"], c["page"]) for c in cand}),
                         "observations": count, "unmatched": s["unmatched_observation_count"],
                         "missed": [r["type"] for r in s["per_injection"] if not r["detected"]], **tokens(arm, p["id"])})
        result[arm] = {"papers": rows, "ci_strict": bootstrap([(r["strict"], r["injected"]) for r in rows]),
                       "ci_upper": bootstrap([(r["upper"], r["injected"]) for r in rows])}
    return {"arms": result, "to_judge": to_judge}


def markdown(result: dict) -> str:
    lines = ["| 비교군 | 논문 | 주입 | 엄격 적중 | 후보 포함 상한 | 지적 수 | 호출 | 캐시 쓰기 | 캐시 읽기 | 출력 | API 환산 USD | 초 |",
             "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for arm, data in result["arms"].items():
        for r in data["papers"]:
            lines.append(f"| {arm} | {r['paper']} | {r['injected']} | {r['strict']} | {r['upper']} | {r['observations']} | "
                         f"{r.get('calls', '-')} | {r.get('write', 0):,} | {r.get('read', 0):,} | {r.get('output', 0):,} | "
                         f"{r.get('cost', 0):.2f} | {r.get('seconds', 0):.0f} |")
        rows = data["papers"]
        if rows:
            total = sum(r["injected"] for r in rows)
            lines.append(f"| **{arm}** | 합계 | {total} | **{sum(r['strict'] for r in rows)}** ({sum(r['strict'] for r in rows) / total:.0%}, "
                         f"구간 {data['ci_strict']}) | {sum(r['upper'] for r in rows)} (구간 {data['ci_upper']}) | "
                         f"{sum(r['observations'] for r in rows)} | {sum(r.get('calls', 0) for r in rows)} | "
                         f"{sum(r.get('write', 0) for r in rows):,} | {sum(r.get('read', 0) for r in rows):,} | "
                         f"{sum(r.get('output', 0) for r in rows):,} | {sum(r.get('cost', 0) for r in rows):.2f} | "
                         f"{sum(r.get('seconds', 0) for r in rows):.0f} |")
    return "\n".join(lines)


def write_csv(path, rows):
    if rows:
        with open(path, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)


def false_positive_sheet(arms: list[str]) -> list[dict]:
    """깨끗한 원본에 나온 지적을 사람이 판정할 표로 모은다."""
    rows = []
    for arm in arms:
        for p in dev_papers():
            path = work_dir() / "results" / arm / (p["id"] + "_clean") / "observations.json"
            if path.exists():
                for i, o in enumerate(json.loads(path.read_text(encoding="utf-8"))):
                    rows.append({"arm": arm, "paper": p["id"], "n": i, "severity": o["severity"], "pages": o["pages"],
                                 "claim": o["claim"], "evidence": o["evidence_quote"][:300],
                                 "valid(yes/no)": "", "type(관행무지/과한요구/오독/중복/일반론)": ""})
    return rows


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("arms", nargs="+")
    args = ap.parse_args()
    result = evaluate(args.arms)
    out = work_dir() / "judge"
    out.mkdir(exist_ok=True)
    write_csv(out / "ambiguous.csv", result["to_judge"])
    write_csv(out / "false_positives.csv", false_positive_sheet(args.arms))
    print(markdown(result))
    for arm, d in result["arms"].items():
        for r in d["papers"]:
            print(arm, r["paper"], "놓침(엄격):", ", ".join(r["missed"]))


if __name__ == "__main__":
    main()
