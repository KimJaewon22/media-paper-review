"""dense 임베더. 시험용 HashEmbedder와 BGE-M3."""
import hashlib
import os
import re
import sys
import time
from typing import Protocol

import numpy as np

BGE_MODEL = "BAAI/bge-m3"
LONG_TEXT = 3000  # 이보다 긴 글은 한 편씩 계산한다. 여러 편을 묶으면 메모리가 크게 는다


class Embedder(Protocol):
    name: str

    def encode(self, texts: list[str]) -> np.ndarray: ...


def embed_text(record, prefix: bool = True) -> str:
    """notebooks/embed_colab.ipynb와 같은 규칙이어야 벡터를 재사용할 수 있다."""
    head = f"{record.journal} · {record.year or ''} · {record.title}" if prefix else record.title
    return f"{head}\n{record.abstract}"


def text_hash(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()


class HashEmbedder:
    """단어 해시 가방. 결정적이며 시험용이다. 검색 품질을 말할 수 없다."""
    name = "hash"

    def __init__(self, dim: int = 256):
        self.dim = dim

    def encode(self, texts: list[str]) -> np.ndarray:
        out = np.zeros((len(texts), self.dim), dtype=np.float32)
        for row, text in enumerate(texts):
            for token in re.findall(r"\w+", text.lower()):
                out[row, int.from_bytes(hashlib.sha1(token.encode()).digest()[:4], "big") % self.dim] += 1.0
            if not out[row].any():
                out[row, 0] = 1.0
        return out / np.linalg.norm(out, axis=1, keepdims=True)


class BgeM3Embedder:
    """로컬 캐시의 BGE-M3만 쓴다. 내려받지 않는다."""
    name = "bge-m3"

    def __init__(self, batch_size: int = 8):
        self.batch_size = batch_size
        self._model = None

    def _load(self):
        if self._model is None:
            try:
                from sentence_transformers import SentenceTransformer
            except ImportError as exc:
                raise RuntimeError("sentence-transformers가 없습니다. `uv sync --group models`로 설치하세요.") from exc
            if os.environ.get("PAPER_AGENT_THREADS"):  # 다른 작업과 CPU를 나눠 쓸 때
                import torch

                torch.set_num_threads(int(os.environ["PAPER_AGENT_THREADS"]))
            try:
                self._model = SentenceTransformer(BGE_MODEL, device="cpu", local_files_only=True)
            except OSError as exc:
                raise RuntimeError(f"{BGE_MODEL}이 로컬 캐시에 없습니다. 먼저 모델을 내려받으세요.") from exc
        return self._model

    def encode(self, texts: list[str]) -> np.ndarray:
        model, out = self._load(), {}
        long = [i for i, t in enumerate(texts) if len(t) > LONG_TEXT]
        short = [i for i, t in enumerate(texts) if len(t) <= LONG_TEXT]
        for picked, size in ((short, self.batch_size), (long, 1)):
            if picked:
                found = model.encode([texts[i] for i in picked], batch_size=size, normalize_embeddings=True,
                                     show_progress_bar=False)
                out |= dict(zip(picked, np.asarray(found, dtype=np.float32), strict=True))
        return np.stack([out[i] for i in range(len(texts))])


def make_embedder(name: str) -> Embedder:
    if name == "hash":
        return HashEmbedder()
    if name == "bge-m3":
        return BgeM3Embedder()
    raise ValueError(f"알 수 없는 임베더: {name}")


def peak_memory_mb() -> float | None:
    """이 프로세스의 최대 상주 메모리."""
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("faults", wintypes.DWORD)] + [
                (n, ctypes.c_size_t) for n in ("peak", "working", "qpp", "qp", "qpnp", "qnp", "page", "peakpage")]

        counters = Counters()
        counters.cb = ctypes.sizeof(counters)
        kernel = ctypes.WinDLL("kernel32")
        kernel.GetCurrentProcess.restype = wintypes.HANDLE
        kernel.K32GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
        if not kernel.K32GetProcessMemoryInfo(kernel.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
            return None
        return round(counters.peak / 2**20, 1)
    import resource

    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return round(peak / (2**20 if sys.platform == "darwin" else 2**10), 1)


def benchmark(embedder: Embedder, texts: list[str], sample: int = 100, totals=(400, 3000, 5000)) -> dict:
    """sample편을 재고 전체 소요를 선형으로 예측한다. 모델 적재 시간은 따로 낸다."""
    batch = texts[:sample]
    if not batch:
        raise ValueError("잴 텍스트가 없습니다.")
    start = time.perf_counter()
    embedder.encode(batch[:1])
    load = time.perf_counter() - start
    start = time.perf_counter()
    embedder.encode(batch)
    seconds = max(time.perf_counter() - start, 1e-9)
    return {"embedder": embedder.name, "n": len(batch), "load_seconds": round(load, 2),
            "seconds": round(seconds, 3), "per_second": round(len(batch) / seconds, 2),
            "peak_memory_mb": peak_memory_mb(),
            "projected_seconds": {str(t): round(load + seconds / len(batch) * t, 1) for t in totals}}
