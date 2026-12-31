"""리랭커를 켠 결과와 끈 결과를 같은 후보로 비교한다. LLM 0회, 네트워크 0회. 판정 기준은 docs/decisions/017-reranker.md.

질의는 공개 논문의 초록, 정답은 그 논문이 인용한 표본 안의 논문 3편 이상. 산출물은 .work/rerank/에만 쓴다.

    uv run python -m evals.rerank_compare --date 2026-12-24 [--limit 20]
"""
import argparse
import hashlib
import json
import os
import sys
import time

import numpy as np

from evals.retrieval_eval import citation_queries, split_of
from paper_agent import settings
from paper_agent.paths import work_dir
from paper_agent.rag.embed import BgeM3Embedder
from paper_agent.rag.metrics import ndcg_at, paired_interval, recall_at
from paper_agent.rag.rerank import MODEL, BgeReranker
from paper_agent.rag.retriever import MIN_SCORE, Retriever

os.environ.setdefault("HF_HUB_OFFLINE", "1")  # 허브는 모델을 부를 때에야 import한다

PER_SPLIT = 100  # 해외 질의는 분할마다 이만큼만 (index_compare와 같다)
MAX_SECONDS = 10.0
METRICS = ("recall@5", "ndcg@5")


def lines(path) -> list[dict]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").split("\n") if x]


def sha(text: str) -> str:
    return hashlib.sha1(text.encode()).hexdigest()


def load_corpus(date: str) -> tuple[list[dict], np.ndarray]:
    folder = work_dir() / "corpus" / date
    rows = lines(folder / "corpus.jsonl")
    meta = json.loads((folder / "vectors_bge-m3.json").read_text(encoding="utf-8"))
    assert meta["ids"] == [r["paper_id"] for r in rows], date
    return rows, np.load(folder / "vectors_bge-m3.npy", allow_pickle=False)


def query_groups(date: str, rows: list[dict]) -> dict[str, list[tuple[str, str, set[str]]]]:
    harvest = lines(work_dir() / "corpus" / date / "harvest.jsonl")
    region = {r["work"]["id"].rsplit("/", 1)[-1]: r.get("region", "foreign")
              for r in harvest if r.get("source") == "openalex"}
    where = {r["paper_id"]: "domestic" if r["source"] == "kci" else region.get(r["source_id"], "foreign") for r in rows}
    cited = citation_queries(rows)
    foreign = [q for part in ("dev", "test")
               for q in [q for q in cited if where[q[0]] == "foreign" and split_of(q[0]) == part][:PER_SPLIT]]
    return {"국내": [q for q in cited if where[q[0]] == "domestic"], "해외": foreign}


def cached_vectors() -> dict[str, np.ndarray]:
    """기존 평가의 캐시는 읽기만 한다. 키는 sha1(초록)."""
    corpus = work_dir() / "corpus"
    saved = {}
    for path in [*sorted(corpus.glob("*/eval_queries.npz")), corpus / "compare_queries.npz",
                 work_dir() / "rerank" / "queries.npz"]:
        if path.exists():
            saved |= dict(np.load(path, allow_pickle=False))
    return saved


def embed_missing(texts: list[str], saved: dict) -> None:
    todo = sorted({t for t in texts if sha(t) not in saved}, key=len)
    if not todo:
        return
    path = work_dir() / "rerank" / "queries.npz"
    path.parent.mkdir(exist_ok=True)
    mine = dict(np.load(path, allow_pickle=False)) if path.exists() else {}
    model = BgeM3Embedder()
    for start in range(0, len(todo), 32):  # 끊겨도 이어서 한다
        batch = todo[start:start + 32]
        mine |= dict(zip([sha(t) for t in batch], model.encode(batch), strict=True))
        np.savez(path, **mine)
        saved |= mine
        print(f"질의 임베딩 {start + len(batch)}/{len(todo)}", file=sys.stderr, flush=True)


def candidate_pool(retriever: Retriever, own: str, text: str, vector) -> list[int]:
    order, cosine = retriever.rank(text, vector)
    return [i for i in order if retriever.records[i]["paper_id"] != own and cosine[i] >= MIN_SCORE]


def resume_key(text: str, ids: list[str]) -> str:
    return sha(json.dumps([text, ids, settings.RERANK_CANDIDATES, settings.RERANK_MAX_LENGTH, MODEL]))


def judge(diffs: dict[str, dict[str, float]], ndcg_low: dict[str, float], seconds: float) -> list[tuple[str, bool]]:
    """017 문서의 기준 세 가지. diffs는 반올림하지 않은 켬-끔 평균 차이다(허용 오차는 부동소수 몫)."""
    return [("국내와 해외 어느 쪽도 나빠지지 않음", all(d >= -1e-12 for g in diffs.values() for d in g.values())),
            ("적어도 한 묶음의 nDCG@5 차이 95% 구간 하한이 0보다 큼", any(low > 0 for low in ndcg_low.values())),
            (f"질의당 추가 시간 평균 {MAX_SECONDS:.0f}초 이하", seconds <= MAX_SECONDS)]


def estimate(count: int) -> str:
    path = work_dir() / "rerank" / f"speed_{settings.RERANK_CANDIDATES}.json"
    if not path.exists():
        return "미측정"
    return f"약 {count * json.loads(path.read_text(encoding='utf-8'))['mean_seconds'] / 60:.0f}분"


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", required=True, help="corpus 실행 날짜")
    ap.add_argument("--limit", type=int, help="동작 확인용 질의 수. 판정을 내지 않는다")
    args = ap.parse_args()
    rows, vectors = load_corpus(args.date)
    groups = query_groups(args.date, rows)
    if args.limit is not None:
        groups = {"국내": groups["국내"][:args.limit // 2], "해외": groups["해외"][:args.limit - args.limit // 2]}
    empty = [name for name, queries in groups.items() if not queries]
    if empty:
        sys.exit(f"{', '.join(empty)} 질의가 0개입니다(인용 3편 이상인 논문이 없거나 --limit이 너무 작음). 결과를 쓰지 않습니다.")

    saved = cached_vectors()
    texts = [q[1] for queries in groups.values() for q in queries]
    missing = len({t for t in texts if sha(t) not in saved})
    counts = ", ".join(f"{name} {len(queries)}" for name, queries in groups.items())
    print(f"질의 {counts} / 없는 질의 벡터 {missing} / 재순위 예상(상한) {estimate(len(texts))}", flush=True)
    embed_missing(texts, saved)

    reranker = BgeReranker()
    retriever = Retriever(rows, vectors, BgeM3Embedder(), reranker)
    ids = [r["paper_id"] for r in rows]
    n = retriever.candidates
    log = work_dir() / "rerank" / f"{args.date}.jsonl"
    log.parent.mkdir(exist_ok=True)
    done = {}
    for line in log.read_text(encoding="utf-8").split("\n") if log.exists() else []:
        try:
            row = json.loads(line)
            done[row["key"]] = row
        except json.JSONDecodeError:  # 끊기며 반만 적힌 줄
            pass
    plan = []
    for name, queries in groups.items():
        for own, text, gold in queries:
            pool = candidate_pool(retriever, own, text, saved[sha(text)])
            plan.append((name, text, gold, pool, resume_key(text, [ids[i] for i in pool[:n]])))
    todo = [p for p in plan if p[4] not in done]
    print(f"남은 질의 {len(todo)}/{len(plan)} / 예상 {estimate(len(todo))}", flush=True)

    if todo:
        first = next((p for p in todo if p[3]), None)
        if first:
            reranker.score([(first[1], rows[first[3][0]]["title"])])  # 모델 불러오기는 시간에서 뺀다
        with log.open("a", encoding="utf-8") as handle:
            handle.write("\n")
            for count, (_, text, _, pool, key) in enumerate(todo, 1):
                start = time.perf_counter()
                order = retriever.rerank([text], pool, pool[:n], keep=n)
                seconds = time.perf_counter() - start
                if retriever.rerank_failures:
                    sys.exit("재순위가 실패해 중단합니다(끈 결과를 켠 결과로 채점하지 않음).")
                done[key] = {"key": key, "ids": [ids[i] for i in order], "seconds": seconds}
                handle.write(json.dumps(done[key]) + "\n")
                handle.flush()
                print(f"재순위 {count}/{len(todo)} {seconds:.1f}초", file=sys.stderr, flush=True)

    out = {"date": args.date, "corpus": len(rows), "limit": args.limit, "candidates": n, "groups": {}}
    diffs, lows = {}, {}
    for name, queries in groups.items():
        off, on = [], []
        for _, _, gold, pool, key in (p for p in plan if p[0] == name):
            for arm, ranked in ((off, [ids[i] for i in pool[:5]]), (on, done[key]["ids"][:5])):
                arm.append((recall_at(ranked, gold, k=5), ndcg_at(ranked, gold, k=5)))
        group = {"queries": len(queries)}
        diffs[name] = {}
        for at, metric in enumerate(METRICS):
            a, b = [x[at] for x in on], [x[at] for x in off]
            diffs[name][metric] = float(np.mean(np.subtract(a, b)))
            interval = paired_interval(a, b)
            group[metric] = {"off": round(float(np.mean(b)), 4), "on": round(float(np.mean(a)), 4),
                             "diff": diffs[name][metric], "diff_95": interval}
            if metric == "ndcg@5":
                lows[name] = interval[0]
        out["groups"][name] = group
    spent = [done[p[4]]["seconds"] for p in plan]
    out["extra_seconds"] = {"mean": round(float(np.mean(spent)), 3), "median": round(float(np.median(spent)), 3),
                            "max": round(max(spent), 3)}
    if args.limit is None:
        checks = judge(diffs, lows, float(np.mean(spent)))
        out["criteria"] = [{"name": name, "pass": passed} for name, passed in checks]
        out["decision"] = "켠다" if all(passed for _, passed in checks) else "켜지 않는다"
    else:
        out["note"] = "동작 확인용: 켤지 판단하지 않음"
    text = json.dumps(out, ensure_ascii=False, indent=1)
    (log.parent / f"{args.date}{'' if args.limit is None else '.limit'}.json").write_text(text, encoding="utf-8")
    print(text)
    if args.limit is None:
        for name, passed in checks:
            print(f"{'통과' if passed else '실패'}: {name}")
        print(f"결론: {out['decision']}")
    else:
        print(out["note"])


if __name__ == "__main__":
    main()
