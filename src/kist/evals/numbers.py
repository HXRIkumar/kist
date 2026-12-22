"""The arithmetic behind the published numbers, from Switchboard's evaluation code."""

from __future__ import annotations

import math
from collections.abc import Sequence

import numpy as np


def pass_hat_k(passes_per_case: Sequence[Sequence[bool]], k: int) -> float:
    """The chance that k attempts at the same case all succeed, averaged over cases. An average hides unreliability."""
    return float(np.mean([math.comb(sum(p), k) / math.comb(len(p), k) for p in passes_per_case]))


def bootstrap(per_case: Sequence[Sequence[float]], n: int = 4000, seed: int = 0) -> tuple[float, float, float]:
    """Mean and 95% interval, resampling whole cases, because attempts at the same case are alike."""
    means = np.array([np.mean(v) for v in per_case], dtype=float)
    picks = np.random.default_rng(seed).integers(0, len(means), size=(n, len(means)))
    low, high = np.percentile(means[picks].mean(axis=1), [2.5, 97.5])
    return float(means.mean()), float(low), float(high)


def wilson(hits: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% interval for a share. It stays sensible at 0% and 100%, unlike the usual formula."""
    if n == 0:
        return 0.0, 1.0
    p = hits / n
    centre, spread = p + z * z / (2 * n), z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return max(0.0, (centre - spread) / (1 + z * z / n)), min(1.0, (centre + spread) / (1 + z * z / n))
