"""비교군 B: v2 balanced를 .work/v2 사본에서 실행한다. 사본에는 사용량 기록 한 줄만 더한다."""
import argparse
import json
import subprocess
import sys
import time

from paper_agent.llm.auth import child_env, reject_api_keys
from paper_agent.llm.ledger import Ledger
from paper_agent.paths import work_dir

from .dataset import build_case, dev_papers

MAX_CALLS = 8
PATCH_AT = "                            finish_reason = payload.get(\"stop_reason\") or payload.get(\"finish_reason\")\n"
PATCH = ("                            open(os.environ['V2_USAGE_LOG'], 'a', encoding='utf-8').write(json.dumps("
         "{'stage': current_stage.get(), 'usage': payload.get('usage'), 'cost': payload.get('total_cost_usd'),"
         " 'models': list(payload.get('modelUsage') or {})}) + '\\n')\n")


def prepare():
    root = work_dir() / "v2"
    source = root / "media_review" / "llm.py"
    text = source.read_text(encoding="utf-8")
    if "V2_USAGE_LOG" not in text:
        assert text.count(PATCH_AT) == 1
        source.write_text(text.replace(PATCH_AT, PATCH_AT + PATCH), encoding="utf-8")
    return root


def run_one(root, case, name, ledger):
    out = work_dir() / "results" / "B" / name
    if (out / "observations.json").exists():
        return
    out.mkdir(parents=True, exist_ok=True)
    left = ledger.cap - ledger.total()
    if left < MAX_CALLS:
        raise SystemExit("남은 호출이 부족해 v2를 시작하지 않습니다.")
    reject_api_keys()
    log = out / "usage.jsonl"
    before = len(log.read_text(encoding="utf-8").splitlines()) if log.exists() else 0
    started = time.time()
    result = subprocess.run(
        [sys.executable, "-m", "media_review.cli", str(case / "mutated.pdf"), "--backend", "claude", "--allow-external",
         "--mode", "balanced", "--max-llm-calls", str(MAX_CALLS), "--request-retries", "0", "--request-timeout", "420",
         "--output-root", str(out / "runs")],
        cwd=root, env=child_env({"V2_USAGE_LOG": str(log)}), capture_output=True, text=True, encoding="utf-8", errors="replace")
    seconds = time.time() - started
    usage = [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()][before:] if log.exists() else []
    logs = sorted((out / "runs").rglob("call_log.json"))
    attempts = len(usage)
    if logs:
        data = json.loads(logs[-1].read_text(encoding="utf-8"))
        rows = data if isinstance(data, list) else data.get("calls", [])
        attempts = max(attempts, len(rows))
    if result.returncode != 0:
        attempts = max(attempts, 1)
    for u in usage:
        ledger.record_external(1, run=f"B/{name}", stage="v2:" + u["stage"], model=",".join(u["models"]))
    if attempts > len(usage):
        ledger.record_external(attempts - len(usage), run=f"B/{name}", stage="v2:failed")
    (out / "meta.json").write_text(json.dumps({"seconds": seconds, "calls": attempts, "usage": usage,
                                               "exit": result.returncode}, indent=1), encoding="utf-8")
    (out / "stderr.txt").write_text(result.stderr[-4000:] + result.stdout[-2000:], encoding="utf-8")
    found = sorted((out / "runs").rglob("observations.json"))
    if result.returncode == 0 and found:
        (out / "observations.json").write_bytes(found[-1].read_bytes())
    print(name, "exit", result.returncode, "호출", attempts, round(seconds), "초", flush=True)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", action="store_true")
    args = ap.parse_args()
    print(f"예상 호출: 논문당 5~7회, 상한 {MAX_CALLS}회 × {len(dev_papers())}편")
    if args.run:
        root, ledger = prepare(), Ledger()
        for p in dev_papers():
            run_one(root, build_case(p), p["id"], ledger)


if __name__ == "__main__":
    main()
