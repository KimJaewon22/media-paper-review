"""저장된 원고 분석의 질의로 두 표본의 검색 결과를 나란히 뽑는다. LLM 0회. 결과는 .work에만 둔다.

점수 하한을 끄고 뽑아 하한 위아래를 함께 볼 수 있게 한다. 주제가 맞는지는 사람이나 검토자가 따로 적는다.
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np

from paper_agent.ingest.model import Manuscript
from paper_agent.paths import work_dir
from paper_agent.rag import retriever as module
from paper_agent.rag.embed import make_embedder


class Cached:
    name = "bge-m3"

    def __init__(self):
        self.inner, self.seen = make_embedder("bge-m3"), {}

    def encode(self, texts):
        new = [t for t in dict.fromkeys(texts) if t not in self.seen]
        if new:
            self.seen |= dict(zip(new, self.inner.encode(new), strict=True))
        return np.stack([self.seen[t] for t in texts])


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--dates", nargs="+", required=True)
    ap.add_argument("--papers", nargs="+", required=True, help="이름=실행 폴더")
    args = ap.parse_args()
    embedder, out = Cached(), {}
    module.MIN_SCORE = -1.0  # 이 스크립트 안에서만 끈다
    for day in args.dates:
        folder = work_dir() / "corpus" / day
        rows = [json.loads(x) for x in (folder / "corpus.jsonl").read_text(encoding="utf-8").split("\n") if x]
        found = module.Retriever(rows, np.load(folder / "vectors_bge-m3.npy", allow_pickle=False), embedder)
        for item in args.papers:
            name, _, path = item.partition("=")
            claims = json.loads((Path(path) / "map.json").read_text(encoding="utf-8"))["core_claims"]
            manuscript = Manuscript.model_validate_json((Path(path) / "manuscript.json").read_text(encoding="utf-8"))
            hits = found.for_claims(claims, manuscript)["claims"]
            out.setdefault(name, {})[day] = [
                {"claim": c["id"], "query": c["query_en"], "query_ko": c["query_ko"],
                 "hits": [{k: h[k] for k in ("paper_id", "title", "year", "journal", "score", "already_cited")}
                          | {"abstract": h["abstract"][:300]} for h in hits.get(c["id"], [])]} for c in claims]
    path = work_dir() / "literature_compare.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(path, {n: {d: sum(len(c["hits"]) for c in v) for d, v in x.items()} for n, x in out.items()})


if __name__ == "__main__":
    main()
