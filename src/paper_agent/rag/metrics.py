import math


def recall_at(ranked: list, gold: set, k: int = 10) -> float:
    return len(set(ranked[:k]) & gold) / len(gold)


def ndcg_at(ranked: list, gold: set, k: int = 10) -> float:
    dcg = sum(1 / math.log2(i + 2) for i, x in enumerate(ranked[:k]) if x in gold)
    return dcg / sum(1 / math.log2(i + 2) for i in range(min(k, len(gold))))


def mrr(ranked: list, gold: set) -> float:
    return next((1 / (i + 1) for i, x in enumerate(ranked) if x in gold), 0.0)


def paired_interval(a: list[float], b: list[float], rounds: int = 2000, seed: int = 0) -> tuple[float, float]:
    """같은 질의에서 잰 a-b 평균 차이의 95% 부트스트랩 구간."""
    import numpy as np

    gap = np.asarray(a, dtype=float) - np.asarray(b, dtype=float)
    picks = np.random.default_rng(seed).integers(0, len(gap), size=(rounds, len(gap)))
    low, high = np.percentile(gap[picks].mean(axis=1), [2.5, 97.5])
    return round(float(low), 3), round(float(high), 3)
