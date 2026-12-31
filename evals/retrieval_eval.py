"""검색 구성 비교. 사람이 붙인 정답이 없어 자동 정답 두 가지를 쓴다. LLM 0회.

인용: 질의는 초록, 정답은 그 논문이 인용한 표본 안의 논문 3편 이상.
제목 찾기: 질의는 한국어 제목, 정답은 그 논문 자신. 색인에는 초록만 넣어 제목이 그대로 맞는 일을 막는다.
"""
import argparse
import hashlib
import json
import re
import sys

import numpy as np

from paper_agent.paths import work_dir
from paper_agent.rag.bm25 import BM25, kiwi_tokens, rrf, whitespace_tokens
from paper_agent.rag.metrics import mrr, ndcg_at, paired_interval, recall_at

HANGUL = re.compile("[가-힣]")
PER_SPLIT = 100  # 질의 임베딩이 CPU에서 느려 해외 질의는 분할마다 이만큼만 쓴다


def split_of(paper_id: str) -> str:
    return "dev" if int(hashlib.sha1(paper_id.encode()).hexdigest(), 16) % 2 == 0 else "test"


def citation_queries(rows: list[dict]) -> list[tuple[str, str, set[str]]]:
    known = {r["paper_id"] for r in rows}
    found = [(r["paper_id"], r["abstract"], (set(r["references"]) & known) - {r["paper_id"]}) for r in rows]
    return sorted((q for q in found if len(q[2]) >= 3), key=lambda q: hashlib.sha1(q[0].encode()).hexdigest())


def known_item_queries(rows: list[dict]) -> list[tuple[str, str, set[str]]]:
    return [(r["paper_id"], r["title"], {r["paper_id"]}) for r in rows
            if HANGUL.search(r["title"]) and HANGUL.search(r["abstract"])]


def score(ranked: list[str], gold: set[str]) -> tuple[float, float, float]:
    return recall_at(ranked, gold), ndcg_at(ranked, gold), mrr(ranked, gold)


def summary(scores: dict[str, list[tuple]], base: str | None = None) -> dict:
    out = {}
    for name, rows in scores.items():
        means = np.mean(rows, axis=0)
        out[name] = dict(zip(("recall@10", "ndcg@10", "mrr"), (round(float(x), 3) for x in means), strict=True))
        if base and name != base:
            out[name][f"recall-{base}"] = paired_interval([r[0] for r in rows], [r[0] for r in scores[base]])
            out[name][f"mrr-{base}"] = paired_interval([r[2] for r in rows], [r[2] for r in scores[base]])
    return out


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", required=True, help="corpus 실행 날짜")
    ap.add_argument("--part", choices=("korean", "citation"), required=True)
    args = ap.parse_args()
    folder = work_dir() / "corpus" / args.date
    rows = [json.loads(x) for x in (folder / "corpus.jsonl").read_text(encoding="utf-8").split("\n") if x]
    region = {r["work"]["id"].rsplit("/", 1)[-1]: r.get("region", "foreign")
              for r in map(json.loads, filter(None, (folder / "harvest.jsonl").read_text(encoding="utf-8").split("\n")))}
    ids = [r["paper_id"] for r in rows]
    where = {r["paper_id"]: region[r["source_id"]] for r in rows}
    out = {"date": args.date, "corpus": len(rows), "part": args.part, "groups": {}}
    full = [f"{r['title']}\n{r['abstract']}" for r in rows]
    cited = citation_queries(rows)

    if args.part == "korean":
        abstracts = [r["abstract"] for r in rows]
        only = {"a 공백 BM25": BM25(abstracts, whitespace_tokens), "b Kiwi BM25": BM25(abstracts, kiwi_tokens)}
        both = {"a 공백 BM25": BM25(full, whitespace_tokens), "b Kiwi BM25": BM25(full, kiwi_tokens)}
        korean = {r["paper_id"] for r in rows if r["language"] == "ko"}
        plans = [("제목 찾기", known_item_queries(rows), only, False), ("한국어 초록 인용", [q for q in cited if q[0] in korean], both, True)]
        for name, queries, systems, drop_self in plans:
            for part in ("dev", "test"):
                chosen = [q for q in queries if split_of(q[0]) == part]
                scores = {s: [score([ids[d] for d, _ in index.search(q[1], 51) if not (drop_self and ids[d] == q[0])], q[2])
                              for q in chosen] for s, index in systems.items()}
                out["groups"][f"{name} {part}"] = {"queries": len(chosen), "systems": summary(scores, "a 공백 BM25")}
    else:
        from paper_agent.rag.embed import BgeM3Embedder

        vectors = np.load(folder / "vectors_bge-m3.npy", allow_pickle=False)
        chosen = [q for q in cited if where[q[0]] == "domestic"]
        for part in ("dev", "test"):
            chosen += [q for q in cited if where[q[0]] == "foreign" and split_of(q[0]) == part][:PER_SPLIT]
        cache = folder / "eval_queries.npz"
        saved = dict(np.load(cache)) if cache.exists() else {}
        key = {q[0]: hashlib.sha1(q[1].encode()).hexdigest() for q in chosen}
        todo = sorted((q for q in chosen if key[q[0]] not in saved), key=lambda q: len(q[1]))
        model = BgeM3Embedder()
        for start in range(0, len(todo), 32):  # 끊겨도 이어서 한다
            batch = todo[start:start + 32]
            saved |= dict(zip([key[q[0]] for q in batch], model.encode([q[1] for q in batch]), strict=True))
            np.savez(cache, **saved)
        ws, kiwi = BM25(full, whitespace_tokens), BM25(full, kiwi_tokens)
        groups: dict[str, dict[str, list]] = {}
        for own, text, gold in chosen:
            dense = [int(i) for i in np.argsort(-(vectors @ saved[key[own]]), kind="stable")[:51]]
            blank, morph = ([d for d, _ in index.search(text, 51)] for index in (ws, kiwi))
            ranks = {"a 공백 BM25": blank, "b Kiwi BM25": morph, "c' dense(접두어)": dense, "d' b+c' RRF": rrf([morph, dense])}
            for system, order in ranks.items():
                ranked = [ids[d] for d in order if ids[d] != own]
                groups.setdefault(f"{where[own]} {split_of(own)}", {}).setdefault(system, []).append(score(ranked, gold))
        for name, scores in sorted(groups.items()):
            out["groups"][name] = {"queries": len(scores["a 공백 BM25"]), "systems": summary(scores, "c' dense(접두어)")}
    text = json.dumps(out, ensure_ascii=False, indent=1)
    (folder / f"eval_{args.part}.json").write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
