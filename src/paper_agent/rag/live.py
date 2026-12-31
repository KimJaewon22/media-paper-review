"""읽어 볼 만한 문헌 목록. 저장된 색인에서 찾고, 사용자가 동의하면 OpenAlex에서 찾은 것을 합친다. LLM을 부르지 않는다.

밖으로 나가는 것은 사용자가 확인한 검색어뿐이다. 제목과 초록은 PC 안에서 순위를 매길 때만 쓴다.
"""
import time
from datetime import date

import numpy as np

from . import terms as term_rules
from .bm25 import BM25, rrf
from .embed import embed_text
from .exclude import Known
from .records import PaperRecord, normalize_title, openalex_to_record
from .retriever import MIN_SCORE
from .sources import SELECT, WORKS_URL, env_value

MAX_CANDIDATES = 60  # 원고당 OpenAlex에서 받는 최대 편수
KEEP = 20            # BM25로 줄여 임베딩하는 편수
STORED = 30          # 저장된 색인에서 순위를 겨루게 할 편수
SHOW = 10
NOTICE = ("제목과 초록이 원고와 비슷해 읽어 볼 만한 문헌입니다. 원고가 빠뜨린 선행연구라는 뜻이 아니며, "
          "관련이 있는지는 직접 읽고 판단해 주세요.")


class LiveRecord(PaperRecord):
    place: tuple[str, str, str] | None = None  # 권, 호, 첫 쪽. 제목의 언어가 달라도 같은 논문을 알아보는 데 쓴다


def _record(work: dict, today: str) -> LiveRecord:
    biblio = work.get("biblio") or {}
    place = tuple(str(biblio.get(k) or "") for k in ("volume", "issue", "first_page"))
    return LiveRecord(**openalex_to_record(work, today).model_dump(), place=place if all(place) else None)


def fetch(client, sent: list[str], until: int | None = None) -> tuple[list[LiveRecord], list[dict], str]:
    """(후보, 검색어별 편수, 멈춘 이유). 한도 오류가 나면 받은 데까지만 쓰고 다시 부르지 않는다."""
    size, today = MAX_CANDIDATES // len(sent), date.today().isoformat()
    out, found, stopped = [], [], ""
    for term in sent:
        conditions = f"title_and_abstract.search:{term},has_abstract:true,type:article|review"
        if until:
            conditions += f",to_publication_date:{until}-12-31"
        params = {"filter": conditions, "per-page": size, "select": SELECT}
        key = env_value("OPENALEX_API_KEY")
        if key:
            params["api_key"] = key
        try:
            data = client.get(WORKS_URL, params, attempts=1)
        except RuntimeError as exc:
            stopped = str(exc)
            break
        rows = [_record(w, today) for w in (data.get("results") or [])[:size]]
        found.append({"term": term, "total": (data.get("meta") or {}).get("count"), "received": len(rows)})
        out += rows
    unique: dict[str, LiveRecord] = {}
    seen = set()  # 같은 논문이 한글과 영어로 따로 등록된 경우까지 하나로 본다
    for r in out:
        same = {normalize_title(r.title)} | ({(r.year, *r.place)} if r.place else set())
        if r.title and len(r.abstract) >= 100 and r.paper_id not in unique and not same & seen:
            unique[r.paper_id] = r
            seen |= same
    return list(unique.values()), found, stopped


def local_queries(m, paper_map: dict) -> list[str]:
    """PC 안에서만 쓰는 질의: 제목, 초록, 저장된 분석의 주장."""
    rows = [paper_map.get("title", ""), term_rules.abstract(m)]
    for claim in (paper_map.get("core_claims") or [])[:5]:
        rows += [claim.get("query_en", ""), claim.get("query_ko", "")]
    return [r for r in dict.fromkeys(rows) if r]


def reading_list(m, paper_map: dict, retriever, sent: list[str] = (), client=None, *, until: int | None = None,
                 drop_cited: bool = True, show: int = SHOW, trace: dict | None = None) -> dict:
    """sent가 비어 있으면 저장된 색인만 쓴다. until과 drop_cited, trace는 평가에서만 바꾼다."""
    started = time.perf_counter()
    known, trace = Known(m, paper_map.get("title", "")), {} if trace is None else trace
    dropped = {"own": 0, "cited": 0}

    def usable(record: dict) -> bool:
        if until and (record.get("year") or 0) > until:
            return False
        reason = "own" if known.own(record) else "cited" if drop_cited and known.cited(record) else ""
        if reason:
            dropped[reason] += 1
        return not reason

    received, found, stopped = fetch(client, list(sent), until) if sent else ([], [], "")
    fetched_seconds = time.perf_counter() - started
    queries = local_queries(m, paper_map)
    with retriever.lock:
        vectors = np.asarray(retriever.embedder.encode(queries), dtype=np.float32)
    order = rrf([retriever.rank(q, v)[0][:50] for q, v in zip(queries, vectors, strict=True)])
    picked = []
    for i in order:
        if len(picked) == STORED:
            break
        if usable(retriever.records[i]):
            picked.append(i)
    pool = [(retriever.records[i], retriever.vectors[i], "stored") for i in picked]

    # 이미 색인에 있는 논문은 저장된 벡터를 쓴다
    place = {r["paper_id"]: i for i, r in enumerate(retriever.records)}
    live = [r for r in received if usable(r.model_dump())]
    for r in live:
        i = place.get(r.paper_id)
        if i is not None and i not in picked:
            pool.append((retriever.records[i], retriever.vectors[i], "both"))
    fresh = [r for r in live if r.paper_id not in place]
    index = BM25([f"{r.title}\n{r.abstract}" for r in fresh])
    ranked = rrf([[i for i, _ in index.search(q)] for q in [*queries, *sent]])
    kept = [fresh[i] for i in [*ranked, *(i for i in range(len(fresh)) if i not in ranked)][:KEEP]]
    if kept:
        with retriever.lock:
            new = np.asarray(retriever.embedder.encode([embed_text(r) for r in kept]), dtype=np.float32)
        pool += [(r.model_dump(), v, "live") for r, v in zip(kept, new, strict=True)]

    rows = []
    for record, vector, origin in pool:
        cosine = vectors @ vector
        if float(cosine.max()) >= MIN_SCORE:  # 하한은 기존 검색과 같은 뜻(가장 가까운 질의와의 유사도)이다
            rows.append({"paper_id": record["paper_id"], "title": record["title"], "year": record["year"],
                         "journal": record["journal"], "origin": origin, "source": record.get("source", ""), "score": round(float(cosine.mean()), 4),
                         "best": round(float(cosine.max()), 4), "abstract": record["abstract"][:300]})
    rows.sort(key=lambda r: (-r["score"], r["paper_id"]))
    trace |= {"received": received, "kept": kept, "stored": [retriever.records[i] for i in picked], "ranked": rows}
    scope = f"저장된 색인 {len(retriever.records)}편"
    if found:
        scope += f"과 OpenAlex에서 받은 {len(received)}편"
    return {"items": rows[:show], "notice": NOTICE, "scope": f"{scope}의 제목과 초록에서 찾았습니다. 전체 문헌을 검색한 것이 아닙니다.",
            "sent": [f["term"] for f in found], "found": found, "dropped": dropped,
            "embedded": len(kept), "message": f"실시간 검색을 끝까지 하지 못했습니다. {stopped}" if stopped else "",
            "seconds": {"openalex": round(fetched_seconds, 1), "total": round(time.perf_counter() - started, 1)}}
