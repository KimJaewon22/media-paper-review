"""이 PC에서 질의 하나를 다시 대조하는 시간과 최대 메모리를 잰다. LLM 0회, 네트워크 0회.

질의는 rerank_compare와 같은 공개 논문 초록(국내 10, 해외 10) 중 벡터가 캐시에 있는 것.

    uv run python -m evals.rerank_speed --date 2026-12-24 --candidates 30 [--with-embedder]
"""
import argparse
import ctypes
import json
import os
import sys
import time
from ctypes import wintypes

import numpy as np

from evals.rerank_compare import cached_vectors, candidate_pool, load_corpus, query_groups, sha
from paper_agent.paths import work_dir
from paper_agent.rag.embed import BgeM3Embedder
from paper_agent.rag.rerank import BgeReranker
from paper_agent.rag.retriever import Retriever

os.environ.setdefault("HF_HUB_OFFLINE", "1")

PER_GROUP = 10


class Counters(ctypes.Structure):  # PROCESS_MEMORY_COUNTERS
    _fields_ = [("cb", wintypes.DWORD), ("faults", wintypes.DWORD)] + [
        (n, ctypes.c_size_t) for n in ("peak", "working", "qpp", "qp", "qpnp", "qnp", "page", "peakpage")]


class MemoryStatus(ctypes.Structure):  # MEMORYSTATUSEX
    _fields_ = [("length", wintypes.DWORD), ("load", wintypes.DWORD)] + [
        (n, ctypes.c_uint64) for n in ("total", "available", "total_page", "avail_page", "total_virtual",
                                       "avail_virtual", "avail_extended")]


def peak_mb() -> tuple[float, float]:
    """이 프로세스의 (최대 상주, 최대 커밋) MB. Windows 전용."""
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.K32GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
    counters = Counters()
    counters.cb = ctypes.sizeof(counters)
    if not kernel.K32GetProcessMemoryInfo(kernel.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
        raise ctypes.WinError(ctypes.get_last_error())
    return round(counters.peak / 2**20, 1), round(counters.peakpage / 2**20, 1)


def free_ram_mb() -> float:
    status = MemoryStatus()
    status.length = ctypes.sizeof(status)
    if not ctypes.WinDLL("kernel32").GlobalMemoryStatusEx(ctypes.byref(status)):
        raise ctypes.WinError()
    return round(status.available / 2**20, 1)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", required=True, help="corpus 실행 날짜")
    ap.add_argument("--candidates", type=int, required=True)
    ap.add_argument("--with-embedder", action="store_true", help="BGE-M3도 메모리에 둔 채 잰다")
    ap.add_argument("--per-group", type=int, default=PER_GROUP, help="국내와 해외에서 각각 잴 질의 수")
    args = ap.parse_args()
    free = free_ram_mb()
    n = args.candidates
    rows, vectors = load_corpus(args.date)
    saved = cached_vectors()
    reranker = BgeReranker()
    embedder = BgeM3Embedder()
    retriever = Retriever(rows, vectors, embedder, reranker)
    retriever.candidates = n

    plan = []
    for name, queries in query_groups(args.date, rows).items():
        picked = []
        for own, text, _ in queries:
            if sha(text) not in saved:
                continue
            pool = candidate_pool(retriever, own, text, saved[sha(text)])[:n]
            if pool:
                picked.append((text, pool))
            if len(picked) == args.per_group:
                break
        print(f"{name} 질의 {len(picked)}/{args.per_group}", file=sys.stderr, flush=True)
        plan += picked
    if not plan:
        sys.exit("캐시에 벡터가 있는 질의가 없습니다. rerank_compare --limit 20을 먼저 돌리세요.")

    base_working, base_commit = peak_mb()
    if args.with_embedder:
        embedder.encode([text for text, _ in plan])  # embedder가 모델을 쥔 채로 남는다
    start = time.perf_counter()
    reranker.score([(plan[0][0], f"{rows[plan[0][1][0]]['title']}\n{rows[plan[0][1][0]]['abstract']}")])
    load = time.perf_counter() - start

    spent = []
    for count, (text, pool) in enumerate(plan, 1):
        start = time.perf_counter()
        retriever.rerank([text], pool, pool, keep=n)
        spent.append(time.perf_counter() - start)
        if retriever.rerank_failures:
            sys.exit("재순위가 실패해 중단합니다. 결과를 쓰지 않습니다.")
        print(f"{count}/{len(plan)} 후보 {len(pool)}개 {spent[-1]:.1f}초", file=sys.stderr, flush=True)

    working, commit = peak_mb()
    sizes = [len(pool) for _, pool in plan]
    out = {"candidates": n, "queries": len(plan), "load_seconds": round(load, 2),
           "mean_seconds": round(float(np.mean(spent)), 3), "median_seconds": round(float(np.median(spent)), 3),
           "max_seconds": round(max(spent), 3), "peak_working_mb": working, "peak_commit_mb": commit,
           "free_ram_mb_at_start": free, "with_embedder": args.with_embedder,
           "before_model_working_mb": base_working, "before_model_commit_mb": base_commit,
           "mean_pool": round(float(np.mean(sizes)), 1), "min_pool": min(sizes)}
    text = json.dumps(out, ensure_ascii=False, indent=1)
    folder = work_dir() / "rerank"
    folder.mkdir(exist_ok=True)
    (folder / f"speed_{n}{'_embedder' if args.with_embedder else ''}.json").write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
