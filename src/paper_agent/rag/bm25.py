"""BM25와 토크나이저. 한국어는 Kiwi 형태소로 나눠 조사가 붙어도 찾는다."""
import math
import re
from collections import Counter
from functools import lru_cache

CONTENT = ("N", "V", "M", "XR", "SL", "SN", "SH")


def whitespace_tokens(text: str) -> list[str]:
    return text.casefold().split()


@lru_cache
def _kiwi():
    from kiwipiepy import Kiwi
    return Kiwi()


def kiwi_tokens(text: str) -> list[str]:
    if not re.search("[가-힣]", text):
        return re.findall(r"[a-z0-9]+", text.casefold())
    return [t.form.casefold() for t in _kiwi().tokenize(text) if t.tag.startswith(CONTENT)]


class BM25:
    def __init__(self, texts: list[str], tokenize=kiwi_tokens, k1: float = 1.2, b: float = 0.75):
        self.tokenize, self.k1, self.b = tokenize, k1, b
        docs = [Counter(tokenize(t)) for t in texts]
        self.lengths = [sum(d.values()) for d in docs]
        self.average = (sum(self.lengths) / len(docs) if docs else 0) or 1
        self.postings: dict[str, list[tuple[int, int]]] = {}
        for i, d in enumerate(docs):
            for term, n in d.items():
                self.postings.setdefault(term, []).append((i, n))
        self.size = len(docs)

    def search(self, query: str, k: int = 50) -> list[tuple[int, float]]:
        scores: dict[int, float] = {}
        for term in set(self.tokenize(query)):
            rows = self.postings.get(term, [])
            idf = math.log(1 + (self.size - len(rows) + .5) / (len(rows) + .5))
            for i, n in rows:
                norm = self.k1 * (1 - self.b + self.b * self.lengths[i] / self.average)
                scores[i] = scores.get(i, 0) + idf * n * (self.k1 + 1) / (n + norm)
        return sorted(scores.items(), key=lambda x: (-x[1], x[0]))[:k]


def rrf(rankings: list[list[int]], k: int = 60, weights: list[float] | None = None) -> list[int]:
    scores: dict[int, float] = {}
    for weight, ranking in zip(weights or [1.0] * len(rankings), rankings, strict=True):
        if not weight:  # 비중 0인 순위는 후보도 더하지 않는다
            continue
        for rank, i in enumerate(ranking, 1):
            scores[i] = scores.get(i, 0) + weight / (k + rank)
    return sorted(scores, key=lambda i: (-scores[i], i))
