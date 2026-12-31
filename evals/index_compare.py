"""색인 여러 개를 같은 질문으로 비교한다. LLM 0회, 네트워크 0회.

정답은 자동 정답이다. 질의는 초록, 정답은 그 논문이 인용한 논문 중 비교하는 색인에 모두 있는 것(3편 이상).
질문과 정답을 고정한 채 후보를 '공통 논문만'과 '색인 전체'로 두 번 잰다.

    uv run python -m evals.index_compare --dates 2026-12-22 2026-12-23 2026-12-24
"""
import argparse
import csv
import functools
import hashlib
import json
import sys

import numpy as np

from evals.retrieval_eval import citation_queries, split_of
from paper_agent.paths import ROOT, work_dir
from paper_agent.rag.bm25 import BM25, rrf
from paper_agent.rag.embed import make_embedder
from paper_agent.rag.metrics import mrr, paired_interval, recall_at
from paper_agent.rag.records import detect_language
from paper_agent.rag.retriever import BM25_WEIGHT

FLOOR = 0.55
PER_SPLIT = 100  # 해외 질의는 분할마다 이만큼만 (12-23 평가와 같다)
PER_WIDE = 200  # 새 색인 기준 질의는 해시 순으로 묶음당 이만큼만
# 눈으로 비교하는 질문. 앞의 셋은 ko_queries.csv의 예시 줄이고 뒤의 둘은 개발용 원고의 주제로 지었다. 점수에는 넣지 않는다
OWN_QUESTIONS = ["'문화가 있는 날' 영화 할인이 국내 영화 관람을 늘리는가", "전자담배 규제에 대한 온라인 여론의 프레임"]


class Index:
    def __init__(self, date: str):
        folder = work_dir() / "corpus" / date
        self.date = date
        self.rows = [json.loads(x) for x in (folder / "corpus.jsonl").read_text(encoding="utf-8").split("\n") if x]
        meta = json.loads((folder / "vectors_bge-m3.json").read_text(encoding="utf-8"))
        assert meta["ids"] == [r["paper_id"] for r in self.rows], date
        self.vectors = np.load(folder / "vectors_bge-m3.npy", allow_pickle=False)
        self.ids = meta["ids"]
        self._bm25 = {}

    def rankings(self, text: str, vector: np.ndarray, only: set[str] | None = None) -> dict[str, list[int]]:
        """dense와 앱의 결합 방식(dense 50 + BM25 50의 RRF). only를 주면 그 논문만 후보다."""
        key = None if only is None else frozenset(only)
        if key not in self._bm25:
            keep = [i for i, p in enumerate(self.ids) if only is None or p in only]
            bm25 = BM25([f"{self.rows[i]['title']}\n{self.rows[i]['abstract']}" for i in keep])
            bm25.search = functools.cache(bm25.search)  # 긴 질의를 같은 후보로 여러 번 찾는다
            self._bm25[key] = (keep, bm25)
        keep, bm25 = self._bm25[key]
        cosine = self.vectors[keep] @ vector
        dense = [keep[int(i)] for i in np.argsort(-cosine, kind="stable")[:51]]
        words = [keep[i] for i, _ in bm25.search(text, 51)]
        return {"dense": dense, "결합": rrf([dense[:50], words[:50]], weights=[1.0, BM25_WEIGHT])}


def embed_all(texts: list[str]) -> dict[str, np.ndarray]:
    """끊겨도 이어서 하고, 12-23 평가에서 만든 질의 벡터도 다시 쓴다."""
    folder = work_dir() / "corpus"
    cache = folder / "compare_queries.npz"
    saved = {}
    for path in (folder / "2026-12-23" / "eval_queries.npz", cache):
        if path.exists():
            saved |= dict(np.load(path))
    keys = {t: hashlib.sha1(t.encode()).hexdigest() for t in texts}
    todo = sorted({t for t in texts if keys[t] not in saved}, key=len)
    model = make_embedder("bge-m3")
    for start in range(0, len(todo), 32):
        batch = todo[start:start + 32]
        saved |= dict(zip([keys[t] for t in batch], model.encode(batch), strict=True))
        np.savez(cache, **saved)
        print(f"질의 임베딩 {start + len(batch)}/{len(todo)}", file=sys.stderr, flush=True)
    return {t: saved[keys[t]] for t in texts}


def score(index: Index, queries, vectors, only) -> dict[str, list[tuple[float, float]]]:
    out = {"dense": [], "결합": []}
    for own, text, gold in queries:
        for system, order in index.rankings(text, vectors[text], only).items():
            ranked = [index.ids[i] for i in order if index.ids[i] != own]
            out[system].append((recall_at(ranked, gold), mrr(ranked, gold)))
    return out


def mean(rows):
    return [round(float(x), 3) for x in np.mean(rows, axis=0)]


def compare(name: str, indexes: list[Index], queries, vectors, common: set[str]) -> dict:
    """첫 색인의 공통 후보 값을 기준으로 같은 질문을 색인마다 두 번 잰다."""
    out = {"group": name, "queries": len(queries), "common_papers": len(common), "rows": []}
    base = None
    for index in indexes:
        for scope, only in (("공통 논문만", common), ("색인 전체", None)):
            scores = score(index, queries, vectors, only)
            if base is None:
                base = scores
            row = {"date": index.date, "papers": len(index.ids), "candidates": scope}
            for system, values in scores.items():
                recall, rank = mean(values)
                row[system] = {"recall@10": recall, "mrr": rank,
                               "recall_diff_95": paired_interval([v[0] for v in values], [v[0] for v in base[system]])}
            out["rows"].append(row)
    return out


def cited_found(name: str, indexes: list[Index], queries, vectors, refs: dict[str, set[str]]) -> dict:
    """상위 10편에 든 실제 인용 문헌 수. 정답에 새로 들어온 논문도 넣는다(결과를 본 뒤 더한 지표)."""
    out = {"group": name, "queries": len(queries), "rows": []}
    base = None
    for index in indexes:
        found = {"dense": [], "결합": []}
        for own, text, _ in queries:
            for system, order in index.rankings(text, vectors[text]).items():
                top = [index.ids[i] for i in order if index.ids[i] != own][:10]
                found[system].append(len(refs[own] & set(top)))
        base = base or found
        out["rows"].append({"date": index.date, "papers": len(index.ids)} | {
            system: {"mean": round(float(np.mean(values)), 3), "total": int(sum(values)),
                     "diff_95": paired_interval(values, base[system])} for system, values in found.items()})
    return out


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--dates", nargs=3, required=True, help="397편, 3,000편, 새 색인의 날짜")
    args = ap.parse_args()
    small, middle, new = (Index(d) for d in args.dates)

    common_small = set(small.ids) & set(middle.ids) & set(new.ids)
    common_middle = set(middle.ids) & set(new.ids)

    def fixed(rows, common):
        """정답을 공통 논문으로 고정한다. 질의 논문은 공통에 없어도 된다."""
        ids = {r["paper_id"] for r in rows}
        keep = ids & common
        found = citation_queries(rows)
        return [(o, t, g & keep) for o, t, g in found if len(g & keep) >= 3]

    queries_small = [q for q in fixed(small.rows, common_small) if q[0] in common_small]
    all_middle = [q for q in fixed(middle.rows, common_middle) if q[0] in common_middle]
    harvest = (work_dir() / "corpus" / middle.date / "harvest.jsonl").read_text(encoding="utf-8").split("\n")
    region = {r["work"]["id"].rsplit("/", 1)[-1]: r.get("region", "foreign") for r in map(json.loads, filter(None, harvest))}
    where = {r["paper_id"]: region[r["source_id"]] for r in middle.rows}
    domestic = [q for q in all_middle if where[q[0]] == "domestic"]
    foreign = [q for part in ("dev", "test")
               for q in [q for q in all_middle if where[q[0]] == "foreign" and split_of(q[0]) == part][:PER_SPLIT]]
    # 한국어 초록인 논문의 인용 찾기. 새 색인에 새로 들어온 논문도 질문이 된다
    korean = [q for q in fixed(new.rows, common_middle) if detect_language(q[1]) == "ko"]

    with (ROOT / "evals" / "ko_queries.csv").open(encoding="utf-8-sig", newline="") as handle:
        sheet = list(csv.reader(handle))[1:]
    usable = [r for r in sheet if r[1].strip() and r[4].strip() and "예시" not in r[3]]
    shown = [r[1] for r in sheet if r[1].strip()][:3] + OWN_QUESTIONS
    titles = sorted((r for r in new.rows if detect_language(r["title"]) == "ko"),
                    key=lambda r: hashlib.sha1(r["paper_id"].encode()).hexdigest())[:100]

    # 위의 질문은 공통 논문을 3편 이상 인용한 것만이라 이전 색인에 유리하다. 새 색인 전체를 기준으로도 고른다
    harvest_new = (work_dir() / "corpus" / new.date / "harvest.jsonl").read_text(encoding="utf-8").split("\n")
    home = {r["work"]["id"].rsplit("/", 1)[-1] for r in map(json.loads, filter(None, harvest_new))
            if r.get("region") == "domestic"}
    everything = citation_queries(new.rows)
    by_id = {r["paper_id"]: r for r in new.rows}
    wide_home = [q for q in everything if by_id[q[0]]["source_id"] in home][:PER_WIDE]
    wide_korean = [q for q in everything if detect_language(q[1]) == "ko"][:PER_WIDE]

    vectors = embed_all([q[1] for q in queries_small + domestic + foreign + korean + wide_home + wide_korean] + shown + [r["title"] for r in titles])
    groups = [compare("397 공통: 해외 인용", [small, middle, new], queries_small, vectors, common_small),
              compare("3,000 공통: 국내 논문의 인용", [middle, new], domestic, vectors, common_middle),
              compare("3,000 공통: 해외 논문의 인용", [middle, new], foreign, vectors, common_middle),
              compare("3,000 공통: 한국어 초록의 인용", [middle, new], korean, vectors, common_middle)]

    refs = {r["paper_id"]: (set(r["references"]) & set(new.ids)) - {r["paper_id"]} for r in new.rows}
    cited = [cited_found(name, [middle, new], queries, vectors, refs)
             for name, queries in (("국내 논문", domestic), ("해외 논문", foreign), ("한국어 초록", korean),
                                   ("국내 논문(새 색인 기준)", wide_home), ("한국어 초록(새 색인 기준)", wide_korean))]

    examples = []
    for question in shown:
        item = {"question": question, "hits": {}}
        for index in (middle, new):
            order = index.rankings(question, vectors[question])["결합"][:10]
            item["hits"][index.date] = [{"title": index.rows[i]["title"], "journal": index.rows[i]["journal"],
                                         "year": index.rows[i]["year"],
                                         "score": round(float(index.vectors[i] @ vectors[question]), 3)} for i in order]
        examples.append(item)

    floor = []
    short = [(r["paper_id"], r["title"], set()) for r in titles]
    for name, queries in (("긴 질의(초록)", domestic + foreign), ("짧은 질의(한국어 제목 100개)", short)):
        for index in (small, middle, new):
            top, tenth, above, hit, miss = [], [], [], [], []
            for own, text, gold in queries:
                cosine = index.vectors @ vectors[text]
                order = [i for i in np.argsort(-cosine, kind="stable")[:11] if index.ids[i] != own][:10]
                top.append(cosine[order[0]])
                tenth.append(cosine[order[-1]])
                above.append(sum(cosine[i] >= FLOOR for i in order))
                for i in order:
                    (hit if index.ids[i] in gold else miss).append(float(cosine[i]))
            floor.append({"queries": name, "date": index.date, "n": len(queries),
                          "top1_p10_p50_p90": [round(float(x), 3) for x in np.percentile(top, [10, 50, 90])],
                          "rank10_p50": round(float(np.median(tenth)), 3),
                          "top10_above_floor_mean": round(float(np.mean(above)), 2),
                          "gold_hits_below_floor": round(float(np.mean(np.array(hit) < FLOOR)), 3) if hit else None,
                          "other_hits_below_floor": round(float(np.mean(np.array(miss) < FLOOR)), 3)})

    out = {"dates": args.dates, "korean_sheet_usable": len(usable), "groups": groups, "cited_found": cited, "floor": floor,
           "examples": examples}
    path = work_dir() / "index_compare.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(path)


if __name__ == "__main__":
    main()
