"""앱의 결합 검색(Retriever.rank)에서 BM25 비중을 바꿔 본다. LLM 0회, 네트워크 0회.

질의는 색인 속 논문의 초록(긴 질의)과 제목(짧은 질의), 정답은 그 논문이 인용한 색인 안의 논문(3편 이상).
논문 ID 해시로 절반은 비중을 고르고(dev) 나머지 절반으로 확인한다(test).

    uv run python -m evals.bm25_weight --date 2026-12-24 --live 2026-12-23 --runs ../media-paper-agent-v3/.work/runs
"""
import argparse
import functools
import hashlib
import json
import re
import sys
from pathlib import Path

import numpy as np

from evals.index_compare import Index, embed_all
from evals.retrieval_eval import citation_queries, split_of
from paper_agent.ingest.model import Manuscript
from paper_agent.paths import work_dir
from paper_agent.rag.bm25 import rrf
from paper_agent.rag.exclude import Known
from paper_agent.rag.records import detect_language
from paper_agent.rag.retriever import BM25_WEIGHT, MIN_SCORE, Retriever

WEIGHTS = (0.0, 0.1, 0.25, 0.5, 1.0)
PER_LANGUAGE = 200
# 키워드가 필요한 질의. 낱말은 제목·초록에 있는지 세는 데 쓰며 관련성 판정이 아니다
NAMES = [("문화가 있는 날", "문화가 있는 날"), ("카카오톡 이용 동기", "카카오톡"), ("넷플릭스 이용 만족", "넷플릭스"),
         ("챗GPT 이용 의도", "챗GPT"), ("청탁금지법 언론 보도", "청탁금지법"), ("세월호 보도 프레임", "세월호"),
         ("먹방 시청 효과", "먹방"), ("팬데믹 시기 코로나19 보도", "코로나19"), ("TikTok use among youth", "tiktok"),
         ("Cambridge Analytica scandal", "cambridge analytica"), ("MeToo movement media coverage", "metoo"),
         ("QAnon conspiracy beliefs", "qanon")]


# 주장 질의에서 방향과 효과를 말하는 낱말. 대상과 개념을 말하는 낱말은 남긴다
_DIRECTION = re.compile(r"(증가|감소|정적|부적|효과|관계|영향|차이|없음|더|높음|많음|낮음|적음|동시|지속|유지|개선|또는|방향|반대"
                        r"|increased?|decreased?|positive|negative|effects?|relationship|association|higher|lower|longer|stronger"
                        r"|no|difference|simultaneous|reversed|direction|or|than)")


def keywords(query: str) -> str:
    """화살표와 방향·효과 표현을 뺀 핵심어. 언어와 낱말 순서는 그대로다."""
    words = (w.strip("()") for w in re.split(r"[\s,→]+", query))
    return " ".join(w for w in words if w and not _DIRECTION.fullmatch(w.casefold()))


def sample(rows: list[dict]) -> dict[str, list]:
    """초록의 언어별로 학술지를 돌아가며 뽑아 큰 학술지에 쏠리지 않게 한다."""
    journal = {r["paper_id"]: r["journal"] for r in rows}
    out = {}
    for language in ("ko", "en"):
        shelves: dict[str, list] = {}
        for q in citation_queries(rows):
            if detect_language(q[1]) == language:
                shelves.setdefault(journal[q[0]], []).append(q)
        order = sorted(shelves, key=lambda j: hashlib.sha1(j.encode()).hexdigest())
        picked, depth = [], 0
        while len(picked) < PER_LANGUAGE and any(len(shelves[j]) > depth for j in order):
            picked += [shelves[j][depth] for j in order if len(shelves[j]) > depth]
            depth += 1
        out[language] = picked[:PER_LANGUAGE]
    return out


def found(retriever: Retriever, queries, vectors, weight: float) -> list[tuple[int, int]]:
    """질의마다 (상위 10편, 상위 5편)에 든 정답 수."""
    ids = [r["paper_id"] for r in retriever.records]
    out = []
    for own, text, gold in queries:
        order, _ = retriever.rank(text, vectors[text], weight)
        top = [ids[i] for i in order if ids[i] != own][:10]
        out.append((len(gold & set(top)), len(gold & set(top[:5]))))
    return out


def cells(retriever: Retriever, groups: dict, vectors) -> list[dict]:
    rows = []
    for (kind, language, part), queries in groups.items():
        for weight in WEIGHTS:
            ten, five = np.mean(found(retriever, queries, vectors, weight), axis=0)
            rows.append({"kind": kind, "language": language, "part": part, "queries": len(queries), "weight": weight,
                         "top10": round(float(ten), 3), "top5": round(float(five), 3)})
    return rows


def top10(retriever: Retriever, queries: list[str], vectors, weight: float, skip) -> list[dict]:
    """앱처럼 질의별 순위를 합친다. 원고 자신은 뺀다."""
    rankings, best = [], {}
    for q in queries:
        order, cosine = retriever.rank(q, vectors[q], weight)
        rankings.append(order[:50])
        for i in order[:50]:
            best[i] = max(best.get(i, 0.0), float(cosine[i]))
    rows = [i for i in rrf(rankings) if not skip(retriever.records[i])][:10]
    return [{"title": retriever.records[i]["title"], "score": round(best[i], 3), "below": best[i] < MIN_SCORE}
            for i in rows]


def latest_runs(folder: Path) -> dict:
    """저장된 분석을 원고 파일마다 가장 최근 실행 하나씩. {파일 이름: (map, 전처리 결과)}."""
    runs: dict[str, tuple[float, Path]] = {}
    for path in sorted(folder.iterdir()):
        job = path / "job.json"
        meta = json.loads(job.read_text(encoding="utf-8")) if job.exists() else {}
        name = meta.get("filename", path.name)
        has = (path / "map.json").exists() and "core_claims" in json.loads((path / "map.json").read_text(encoding="utf-8"))
        if has and meta.get("created", 0) >= runs.get(name, (0, None))[0]:
            runs[name] = (meta.get("created", 0), path)
    return {name: (json.loads((path / "map.json").read_text(encoding="utf-8")),
                   Manuscript.model_validate_json((path / "manuscript.json").read_text(encoding="utf-8")))
            for name, (_, path) in runs.items()}


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", required=True)
    ap.add_argument("--live", required=True, help="지금 앱이 쓰는 색인의 날짜")
    ap.add_argument("--runs", type=Path, required=True, help="저장된 실행 폴더 (읽기만 한다)")
    args = ap.parse_args()
    index, live = Index(args.date), Index(args.live)

    title = {r["paper_id"]: r["title"] for r in index.rows}
    groups: dict[tuple, list] = {}
    for language, queries in sample(index.rows).items():
        for part in ("dev", "test"):
            rows = [q for q in queries if split_of(q[0]) == part]
            groups.setdefault(("초록", language, part), []).extend(rows)
            for own, _, gold in rows:  # 제목 질의의 언어는 제목의 언어다
                spoken = "ko" if detect_language(title[own]) == "ko" else "en"
                groups.setdefault(("제목", spoken, part), []).append((own, title[own], gold))

    stored = latest_runs(args.runs)
    texts = [q[1] for rows in groups.values() for q in rows] + [q for q, _ in NAMES]
    for paper, _ in stored.values():
        texts.append(paper["title"])
        for claim in paper["core_claims"][:5]:
            texts += [t for k in ("query_en", "query_ko") if claim.get(k) for t in (claim[k], keywords(claim[k]))]
    vectors = embed_all(list(dict.fromkeys(texts)))

    retrievers = {i.date: Retriever(i.rows, i.vectors, None) for i in (index, live)}
    for retriever in retrievers.values():  # 비중마다 같은 BM25 순위를 다시 계산하지 않는다
        retriever.bm25.search = functools.cache(retriever.bm25.search)
    new = retrievers[index.date]
    scores = cells(new, groups, vectors)

    known_ids = {r["paper_id"] for r in live.rows}
    live_groups = {k: [(o, t, g & known_ids) for o, t, g in v if len(g & known_ids) >= 3] for k, v in groups.items()}
    live_scores = cells(retrievers[live.date], {k: v for k, v in live_groups.items() if v}, vectors)

    names = []
    for date, retriever in retrievers.items():
        texts_of = [f"{r['title']} {r['abstract']}".casefold() for r in retriever.records]
        for query, word in NAMES:
            row = {"date": date, "query": query, "word": word,
                   "papers_with_word": sum(word.casefold() in t for t in texts_of), "by_weight": {}}
            for weight in WEIGHTS:
                order, _ = retriever.rank(query, vectors[query], weight)
                row["by_weight"][str(weight)] = sum(word.casefold() in texts_of[i] for i in order[:10])
            names.append(row)

    claims = {}
    for name, (paper, manuscript) in stored.items():
        known = Known(manuscript, paper["title"])
        rows = [{"id": "제목", "queries": {"제목": [paper["title"]]}}]
        for claim in paper["core_claims"][:5]:
            long = [claim[k] for k in ("query_en", "query_ko") if claim.get(k)]
            rows.append({"id": claim["id"], "queries": {"긴 질의": long, "짧은 질의": [keywords(q) for q in long]}})
        for row in rows:
            row["hits"] = {str(w): {kind: top10(new, q, vectors, w, known.own) for kind, q in row["queries"].items() if q}
                           for w in (1.0, BM25_WEIGHT)}
        claims[name] = {"title": paper["title"], "rows": rows}

    out = {"date": args.date, "live": args.live, "scores": scores, "live_scores": live_scores, "names": names,
           "claims": claims}
    path = work_dir() / "bm25_weight.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(path)


if __name__ == "__main__":
    main()
