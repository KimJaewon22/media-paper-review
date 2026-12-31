"""결과표 보정: 우선순위 상위 15개만의 엄격 적중, 첫 호출이 다른 비교군의 캐시를 읽은 만큼 되돌린 비용. LLM 0회."""
import json
import sys

from paper_agent.llm.ledger import Ledger
from paper_agent.paths import work_dir

from .dataset import dev_papers
from .faultbench.score import score

WRITE_MINUS_READ = 7.8e-6  # 장부의 비용에서 역산한 캐시 쓰기(1시간)와 읽기 단가 차이, 달러/토큰


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    print("| 비교군 | 논문 | 전체 엄격 | 상위 15개 엄격 | 첫 호출이 읽은 캐시 | 환산 USD | 단독 실행 보정 USD |\n|---|---|---:|---:|---:|---:|---:|")
    for arm in sys.argv[1:]:
        for p in dev_papers():
            path = work_dir() / "results" / arm / p["id"] / "observations.json"
            if not path.exists():
                continue
            obs = json.loads(path.read_text(encoding="utf-8"))
            key = json.loads((work_dir() / "cases" / p["id"] / "answer_key.json").read_text(encoding="utf-8"))
            hits = [score(x, key)["overall"]["detected"] for x in (obs, obs[:15])]
            rows = [r for r in Ledger().rows(f"{arm}/{p['id']}") if r["status"] == "ok" and r["run"] == f"{arm}/{p['id']}"]
            read, cost = rows[0]["cache_read"], sum(r["cost_usd"] for r in rows)
            print(f"| {arm} | {p['id']} | {hits[0]} | {hits[1]} | {read:,} | {cost:.2f} | {cost + read * WRITE_MINUS_READ:.2f} |")


if __name__ == "__main__":
    main()
