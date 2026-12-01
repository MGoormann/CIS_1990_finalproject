"""Feature: core.

Statistics required by the handout, Section 4.2 (step 3), using only the standard library.

- Wilson interval: a 95% range for a pass rate measured on a small number of cases.
- Paired table: for each case, did both systems pass, only one, or neither?
- Paired bootstrap: a 95% range for "agent pass rate minus baseline pass rate", found by
  re-drawing whole cases at random many times from the saved results (no model calls).
"""

import math
import random

Z_95 = 1.959963984540054  # the z-value for a 95% interval


def wilson_interval(passes: int, n: int, z: float = Z_95) -> tuple[float, float]:
    if n == 0:
        return (math.nan, math.nan)
    p = passes / n
    denom = 1 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return (max(0.0, center - half), min(1.0, center + half))


def percentile(values: list[float], q: float) -> float:
    """q in [0, 100], linear interpolation between the two nearest values."""
    if not values:
        return math.nan
    s = sorted(values)
    pos = (len(s) - 1) * q / 100
    lo, hi = math.floor(pos), math.ceil(pos)
    return s[lo] + (s[hi] - s[lo]) * (pos - lo)


def paired_counts(a: list[bool], b: list[bool]) -> dict[str, int]:
    if len(a) != len(b):
        raise ValueError("paired lists must have the same length")
    return {
        "both_pass": sum(x and y for x, y in zip(a, b)),
        "agent_only_pass": sum(x and not y for x, y in zip(a, b)),
        "baseline_only_pass": sum(y and not x for x, y in zip(a, b)),
        "both_fail": sum(not x and not y for x, y in zip(a, b)),
    }


def paired_bootstrap_diff(
    a: list[bool], b: list[bool], n_resamples: int = 10_000, seed: int = 0
) -> tuple[float, float, float]:
    """Return (observed difference, lower 2.5%, upper 97.5%) of mean(a) - mean(b).

    Whole case pairs are resampled together, as the handout requires.
    """
    if len(a) != len(b) or not a:
        raise ValueError("need two non-empty paired lists of the same length")
    n = len(a)
    rng = random.Random(seed)
    diffs = [int(x) - int(y) for x, y in zip(a, b)]
    observed = sum(diffs) / n
    samples = []
    for _ in range(n_resamples):
        samples.append(sum(diffs[rng.randrange(n)] for _ in range(n)) / n)
    return observed, percentile(samples, 2.5), percentile(samples, 97.5)
