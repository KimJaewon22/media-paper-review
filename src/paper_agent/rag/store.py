"""Qdrant 저장소. QDRANT_URL이 있으면 서버, 없으면 로컬 모드. alias는 로컬 모드에서도 디스크에 남는다."""
import uuid
from pathlib import Path

from .sources import env_value

ALIAS = "corpus_live"
PAYLOAD_FIELDS = ("paper_id", "title", "abstract", "year", "journal", "doi", "language", "source", "source_id",
                  "license", "collected_at", "references")


def point_id(paper_id: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, paper_id))


class Store:
    """로컬 모드는 폴더를 잠그므로 with 블록 안에서만 쓴다."""

    def __init__(self, work: Path, url: str | None = None):
        from qdrant_client import QdrantClient, models

        self.models = models
        url = url or env_value("QDRANT_URL")
        self.client = QdrantClient(url=url) if url else QdrantClient(path=str(Path(work) / "qdrant"))

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.client.close()

    def exists(self, name: str) -> bool:
        return self.client.collection_exists(name)

    def count(self, name: str) -> int:
        return self.client.count(name, exact=True).count

    def live(self) -> str | None:
        return next((a.collection_name for a in self.client.get_aliases().aliases if a.alias_name == ALIAS), None)

    def recreate(self, name: str, dim: int) -> None:
        if name == self.live():
            raise RuntimeError(f"서비스 중인 컬렉션은 지우지 않습니다: {name}")
        if self.exists(name):
            self.client.delete_collection(name)
        m = self.models
        self.client.create_collection(name, vectors_config=m.VectorParams(size=dim, distance=m.Distance.COSINE))

    def upsert(self, name: str, records, vectors, extra: dict | None = None, batch: int = 256) -> None:
        points = [self.models.PointStruct(
            id=point_id(r.paper_id), vector=[float(x) for x in v],
            payload={**{f: getattr(r, f) for f in PAYLOAD_FIELDS}, **(extra or {})},
        ) for r, v in zip(records, vectors, strict=True)]
        for start in range(0, len(points), batch):
            self.client.upsert(name, points[start:start + batch], wait=True)

    def payloads(self, name: str) -> list[dict]:
        out, offset = [], None
        while True:
            points, offset = self.client.scroll(name, limit=500, offset=offset, with_payload=True)
            out += [p.payload for p in points]
            if offset is None:
                return sorted(out, key=lambda p: p["paper_id"])

    def swap(self, name: str) -> None:
        """한 번의 요청으로 alias를 옮긴다."""
        m = self.models
        operations = []
        if self.live():
            operations.append(m.DeleteAliasOperation(delete_alias=m.DeleteAlias(alias_name=ALIAS)))
        operations.append(m.CreateAliasOperation(
            create_alias=m.CreateAlias(collection_name=name, alias_name=ALIAS)))
        self.client.update_collection_aliases(change_aliases_operations=operations)

    def dense_search(self, vector, k: int = 10, exclude=(), collection: str = ALIAS, only=None) -> list[dict]:
        """only를 주면 그 paper_id만 후보로 본다."""
        m = self.models
        query_filter = None
        if exclude or only is not None:
            query_filter = m.Filter(
                must=None if only is None else [m.HasIdCondition(has_id=[point_id(i) for i in sorted(only)])],
                must_not=[m.HasIdCondition(has_id=[point_id(i) for i in exclude])] if exclude else None)
        points = self.client.query_points(collection, query=[float(x) for x in vector], limit=k,
                                          query_filter=query_filter, with_payload=True).points
        return [{**p.payload, "score": p.score} for p in points]
