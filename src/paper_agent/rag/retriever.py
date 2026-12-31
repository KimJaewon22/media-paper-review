"""원고의 주장으로 문헌을 찾는다. LLM을 부르지 않는다. 구성은 docs/results/retrieval.md의 잠정 선택을 따른다.

수천 편 규모라 Qdrant에서 벡터를 한 번 읽어 메모리에서 결합한다(로컬 모드가 폴더를 잠그는 문제도 피한다).
"""
import logging
import math
import re
import threading
from difflib import SequenceMatcher

import numpy as np

from ..paths import work_dir
from ..settings import MAX_LIT_PER_CLAIM, RERANK_CANDIDATES
from .bm25 import BM25, rrf
from .embed import Embedder, make_embedder
from .exclude import Known
from .records import PaperRecord, normalize_title
from .rerank import Reranker, make_reranker
from .store import ALIAS, Store
from .terms import _IDENTITY, _KEYWORDS, HANGUL, _sentence

logger = logging.getLogger(__name__)

LOW_SCORE = 0.55  # 잠정값. 최고 점수가 이보다 낮으면 예비 질의로 한 번만 다시 찾고
BM25_WEIGHT = 0.25  # dense를 1로 둔 BM25 순위의 비중. 근거는 docs/results/domestic_corpus.md
MAX_LIT = 8  # 제목과 초록으로 한 번에 찾을 때 심사에 넘기는 문헌 수
_HEADING = re.compile(r"(?im)^[ \t\[<【(]*(?:국문\s*초록|국문\s*요약|영문\s*초록|초\s*록|abstract\b)[ \t\]>】):.]*(?=\n|\S)")
MIN_SCORE = 0.55  # 그래도 이보다 낮은 문헌은 버린다. 개발용 3편에서 0.5 안팎은 주제가 다른 문헌이었다


_NOT_TITLE = re.compile(r"(?i)https?:|\bdoi\b|\bvol\b|\bissn\b|\bpp\.|^\s*(?:서\s*론|introduction|참고문헌)\s*$")


# 대문자로 시작하는 낱말 2~3개뿐인 짧은 줄은 저자 이름으로 본다. 제목 둘째 줄이 이 모양이면 함께 빠진다
_NAME = re.compile(r"^(?=.{,30}$)[A-Z][a-z'\-]+(?:,? [A-Z][A-Za-z.'\-]*){1,2}[\s*†‡\d)]*$")


def _title_in(head: str, korean: bool) -> str:
    """초록 앞글에서 제목으로 보이는 가장 긴 줄 묶음. 초록 언어의 줄만 보며, 문장, 주제어, 저자·소속 줄은 뺀다."""
    groups, current = [], []
    for line in [*head.split("\n"), ""]:
        line = " ".join(line.split())
        hangul = len(HANGUL.findall(line))
        language = hangul > len(line) * 0.3 if korean else not hangul and bool(re.search("[A-Za-z]", line))
        if (8 <= len(line) <= 200 and language and line.count(",") < 2 and not line.endswith(",")
                and not _sentence(line) and not _KEYWORDS.match(line) and not _IDENTITY.search(line)
                and not _NOT_TITLE.search(line) and not _HEADING.match(line) and not _NAME.match(line)):
            current.append(line)
        else:
            if current:
                groups.append(" ".join(current[-3:]))
            current = []
    best = max(groups, key=len, default="")
    return best if len(normalize_title(best)) >= 12 else ""


def _without_other_language_tail(body: str) -> str:
    """끝에서부터 본문과 다른 언어인 줄을 뗀다."""
    korean = len(HANGUL.findall(body)) > len(body) * 0.2
    lines = body.rstrip().split("\n")
    while lines and bool(HANGUL.search(lines[-1])) != korean:
        lines.pop()
    return "\n".join(lines)


def front_queries(m, title: str = "") -> list[str]:
    """원고의 제목과 초록. 국문과 영문이 따로 있으면 하나씩, 초록 제목이 없으면 첫 쪽 앞부분.

    title은 분석에서 뽑은 원고 제목이다. 같은 언어의 초록에 붙이고, 없는 언어는 초록 앞글에서 찾는다.
    초록 앞의 다른 글(앞 초록의 끝, 저자 등)은 넣지 않는다.
    """
    first, found = min(m.pages), {}
    for n in sorted(m.pages):
        text = m.pages[n]
        for at in _HEADING.finditer(text):
            body = text[at.end():at.end() + 1800]
            keywords, heading = _KEYWORDS.search(body), _HEADING.search(body, 1)
            ends = [x.start() for x in (keywords, heading) if x]
            body = body[:min(ends)] if ends else body
            if heading and heading.start() == len(body):  # 다음 초록의 제목과 저자가 따라붙는다
                body = _without_other_language_tail(body)
            if len(body) < 200 or "|" in body[:120]:  # 참고문헌의 'Abstract | Full Text' 같은 줄
                continue
            head = text[max(0, at.start() - (600 if n == first else 250)):at.start()]  # 제목은 초록 바로 앞에 있다
            korean = len(HANGUL.findall(body)) > len(body) * 0.2
            found.setdefault(korean, (head, " ".join(body.split())))
    title = " ".join(title.split())
    if found:
        out = []
        for korean in sorted(found):
            head, body = found[korean]
            same = title if bool(HANGUL.search(title)) == korean else ""
            name = same or _title_in(head, korean) or (title if len(found) == 1 else "")
            out.append(f"{name} {body}".strip())
        return out
    text = m.pages[first]
    end = _KEYWORDS.search(text)
    return [q for q in (" ".join((text[:end.start()] if end else text).split())[:2000],) if q]


class Retriever:
    def __init__(self, records: list[dict], vectors: np.ndarray, embedder: Embedder,
                 reranker: Reranker | None = None):
        self.reranker, self.candidates, self.rerank_failures = reranker, RERANK_CANDIDATES, 0
        self.records, self.vectors, self.embedder = records, np.asarray(vectors, dtype=np.float32), embedder
        self.bm25 = BM25([f"{r['title']}\n{r['abstract']}" for r in records])
        self.lock = threading.Lock()

    def rank(self, query: str, vector, weight: float | None = None) -> tuple[list[int], np.ndarray]:
        """weight는 평가에서만 바꾼다."""
        cosine = self.vectors @ vector
        dense = list(np.argsort(-cosine, kind="stable")[:50])
        weights = [1.0, BM25_WEIGHT if weight is None else weight]
        return rrf([[int(i) for i in dense], [i for i, _ in self.bm25.search(query)]], weights=weights), cosine

    def rerank(self, queries: list[str], pool: list[int], default: list[int], keep: int) -> list[int]:
        """pool 앞 candidates개를 질의와 다시 대조한 순서로 keep개. 끄거나 실패하면 default(끈 결과)를 그대로 낸다."""
        if self.reranker is None or not pool or not queries:
            return default
        head = pool[:max(self.candidates, keep)]
        try:
            docs = [f"{self.records[i]['title']}\n{self.records[i]['abstract']}" for i in head]
            with self.lock:
                scores = self.reranker.score([(q, d) for q in queries for d in docs])
            if len(scores) != len(queries) * len(head) or not all(map(math.isfinite, scores)):
                raise ValueError("점수 수가 다르거나 숫자가 아닙니다")
            best = [max(scores[j::len(head)]) for j in range(len(head))]  # 질의가 여럿이면 가장 높은 점수
        except Exception as exc:  # noqa: BLE001 - 재순위가 안 되어도 검색과 검토는 계속한다
            self.rerank_failures += 1
            logger.warning("rerank failed, keeping original order: %s", type(exc).__name__)
            return default
        return [head[j] for j in sorted(range(len(head)), key=lambda j: (-best[j], j))][:keep]

    def _search(self, queries: list[str], vectors, own_title: str,
                keep: int | None = MAX_LIT_PER_CLAIM) -> tuple[list[tuple[int, float]], float]:
        """영어와 한국어 질의 결과를 합친다. 예비 질의를 쓸지 정하는 최고 점수는 keep과 무관하게 앞의 몇 편만 본다."""
        rankings, best = [], {}
        for q, v in zip(queries, vectors, strict=True):
            order, cosine = self.rank(q, v)
            rankings.append(order[:50])
            for i in order[:50]:
                best[i] = max(best.get(i, 0.0), float(cosine[i]))
        merged = [i for i in rrf(rankings) if SequenceMatcher(
            None, normalize_title(self.records[i]["title"]), own_title).ratio() < 0.9][:keep]
        rows = [(i, best[i]) for i in merged]
        return rows, max((s for _, s in rows[:MAX_LIT_PER_CLAIM]), default=0.0)

    def for_claims(self, claims: list[dict], manuscript) -> dict:
        known = Known(manuscript)
        plan = []
        for c in claims[:5]:
            main = [q for q in (c.get("query_en"), c.get("query_ko")) if q] or [c["claim"]]
            plan.append((c["id"], main, [c["fallback_query"]] if c.get("fallback_query") else []))
        texts = [q for _, a, b in plan for q in a + b]
        with self.lock:
            vectors = dict(zip(texts, self.embedder.encode(texts), strict=True)) if texts else {}
        out = {}
        keep = None if self.reranker else MAX_LIT_PER_CLAIM  # 재순위를 켜면 다 거른 뒤에 후보 수를 센다
        for claim_id, main, fallback in plan:
            used = main
            rows, top = self._search(main, [vectors[q] for q in main], "", keep)
            if top < LOW_SCORE and fallback:
                again, top_again = self._search(fallback, [vectors[q] for q in fallback], "", keep)
                if top_again > top:
                    rows, used = again, fallback
            scores = {i: score for i, score in rows if score >= MIN_SCORE and not known.own(self.records[i])}
            first = [i for i, _ in rows[:MAX_LIT_PER_CLAIM] if i in scores]
            order = self.rerank(used, list(scores), first, MAX_LIT_PER_CLAIM)
            out[claim_id] = [self._hit(self.records[i], scores[i], known) for i in order]
        return {"status": "ok", "claims": out, "scope": self.scope}

    @property
    def scope(self) -> str:
        return f"수집한 {len(self.records)}편(제목·초록) 범위에서 찾은 결과이며, 전체 문헌을 검색한 것이 아닙니다."

    def for_manuscript(self, manuscript, title: str = "") -> dict:
        """주장 대신 원고의 제목과 초록으로 한 번 찾는다. 원고 자신과 하한 아래 문헌을 뺀 뒤에 자른다. 형식은 for_claims와 같다."""
        known, queries = Known(manuscript), front_queries(manuscript, title)
        with self.lock:
            vectors = self.embedder.encode(queries) if queries else []
        ranked = [self.rank(q, v) for q, v in zip(queries, vectors, strict=True)]
        scores = {}
        size = max(self.candidates, MAX_LIT) if self.reranker else MAX_LIT
        for i in rrf([order[:50] for order, _ in ranked]):
            score = max(float(cosine[i]) for _, cosine in ranked)
            if score < MIN_SCORE or known.own(self.records[i]):
                continue
            scores[i] = score
            if len(scores) == size:
                break
        order = self.rerank(queries, list(scores), list(scores)[:MAX_LIT], MAX_LIT)
        hits = [self._hit(self.records[i], scores[i], known) for i in order]
        return {"status": "ok", "claims": {"manuscript": hits}, "scope": self.scope}

    @staticmethod
    def _hit(r: dict, score: float, known: Known) -> dict:
        return {"paper_id": r["paper_id"], "title": r["title"], "year": r["year"], "journal": r["journal"],
                "abstract": r["abstract"][:600], "score": round(score, 3), "source": r["source"],
                "already_cited": known.cited(r)}


_cached: Retriever | None = None
_loading = threading.Lock()  # 로컬 Qdrant는 한 번에 하나만 열 수 있다


def load_retriever() -> Retriever | None:
    """서비스 중인 컬렉션이 없거나 모델이 없으면 None. 앱은 문헌 검색 없이도 돈다."""
    with _loading:
        return _load()


def _load() -> Retriever | None:
    global _cached
    if _cached is None:
        with Store(work_dir()) as store:
            name = store.live()
            if not name:
                return None
            points, offset = [], None
            while True:
                batch, offset = store.client.scroll(ALIAS, limit=500, offset=offset, with_payload=True, with_vectors=True)
                points += batch
                if offset is None:
                    break
        points.sort(key=lambda p: p.payload["paper_id"])
        embedder = make_embedder("bge-m3")
        try:
            embedder.encode(["준비"])
        except RuntimeError:
            return None
        records = [PaperRecord.model_validate({"authors": [], **p.payload}).model_dump() for p in points]
        _cached = Retriever(records, np.array([p.vector for p in points]), embedder, make_reranker())
    return _cached
