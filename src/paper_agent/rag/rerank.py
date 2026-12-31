"""검색 후보를 질의와 다시 대조하는 모델. 로컬 캐시의 것만 쓰고 내려받지 않는다. 켜는 곳은 settings.RERANK다."""
from typing import Protocol

from .. import settings

MODEL = "BAAI/bge-reranker-v2-m3"
REVISION = "953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e"  # 받은 버전. 캐시에 main 참조가 없어 꼭 적는다


class Reranker(Protocol):
    def score(self, pairs: list[tuple[str, str]]) -> list[float]: ...


class BgeReranker:
    def __init__(self, max_length: int = settings.RERANK_MAX_LENGTH, batch_size: int = 4):
        self.max_length, self.batch_size = max_length, batch_size
        self._model = None

    def score(self, pairs: list[tuple[str, str]]) -> list[float]:
        if self._model is None:
            from sentence_transformers import CrossEncoder

            self._model = CrossEncoder(MODEL, revision=REVISION, device="cpu", local_files_only=True,
                                       max_length=self.max_length)
        found = self._model.predict(pairs, batch_size=self.batch_size, show_progress_bar=False)
        return [float(x) for x in found]


def make_reranker() -> Reranker | None:
    """꺼져 있으면 None. 모델은 처음 대조할 때 불러온다."""
    return BgeReranker() if settings.RERANK else None
