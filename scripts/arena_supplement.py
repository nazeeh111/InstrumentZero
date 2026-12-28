"""Descriptive paired intervals and exact probability strings for the first study.

This post-audit supplement leaves the frozen analysis and raw draws intact.
"""

from __future__ import annotations

import argparse
import json
import math
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

import arena_study as study
import numpy as np

SOURCE = study.ROOT / "benchmarks/spring-v1/final"
FIELDS = (
    "correct",
    "abstain",
    "false_confident",
    "seconds",
    "readings",
    "revisions",
    "score",
    "estimated",
    "covered",
    "squares",
    "absolute",
    "width",
    "readout",
    "confident",
)
METHODS = study.SELECTORS


def exact(wins, losses):
    """Two-sided equal-direction conditional binomial test, without float underflow."""
    n = wins + losses
    tail = 2 * sum(math.comb(n, i) for i in range(min(wins, losses) + 1))
    return format(min(Decimal(1), Decimal(tail) / Decimal(2**n)), ".10E")


def vector(row, name):
    v = study.metrics(row, name)
    v.update(squares=(v["error"] or 0) ** 2, absolute=v["error"], readout=v["ref_error"])
    return [float(v[k] or 0) for k in FIELDS]


def summarize_means(means):
    x = dict(zip(FIELDS, means.T, strict=True))
    result = {key: x[key] for key in FIELDS[:9]}

    def ratio(key, denom="estimated"):
        return np.divide(x[key], x[denom], out=np.full_like(x[key], np.nan), where=x[denom] != 0)

    result.update(
        relative_rmse=np.sqrt(ratio("squares")),
        mean_abs_relative_error=ratio("absolute"),
        coverage=ratio("covered"),
        relative_width=ratio("width"),
        readout_error=ratio("readout"),
        error_if_confident=ratio("false_confident", "confident"),
    )
    return result


def calculate(source):
    recorded = json.loads((source / "results.json").read_text())
    strata = defaultdict(list)
    blocks = {}
    for row in study.load_rows(source):
        block = row["block"]
        names = sorted(row["outcomes"])
        if block in blocks and blocks[block] != names:
            raise ValueError("Unexpected selector change within a block.")
        blocks[block] = names
        if block == "combinations":
            strata[row["stratum"]].append([vector(row, name) for name in METHODS])
    if len(strata) != 11 or any(len(s) != 100 for s in strata.values()):
        raise ValueError("Expected eleven strata of 100.")
    # Reuse the same resampled case indices for all methods and metrics.
    # Accumulate counts one stratum at a time instead of copying all raw rows.
    means = np.zeros((10001, len(METHODS), len(FIELDS)))
    rng = np.random.default_rng(72387)
    total = 0
    for name in sorted(strata):
        arr = np.asarray(strata[name])
        n = len(arr)
        total += n
        indices = rng.integers(0, n, size=(10000, n))
        counts = np.zeros((10001, n))
        counts[0] = 1
        np.add.at(counts, (1 + np.arange(10000)[:, None], indices), 1)
        means += (counts @ arr.reshape(n, -1)).reshape(means.shape)
    means /= total
    stats = {key: summarize_means(means[:, i, :]) for i, key in enumerate(METHODS)}
    result = {}
    for name in METHODS[1:]:
        original = recorded["contrast_minus"][name]
        intervals = {}
        for metric, v in stats[name].items():
            delta = stats["contrast"][metric] - v
            if not np.isfinite(delta).all():
                intervals[metric] = None
            else:
                intervals[metric] = dict(
                    difference=float(delta[0]),
                    paired_interval=np.quantile(delta[1:], [0.025, 0.975]).tolist(),
                )
        if not np.allclose(
            intervals["correct"]["paired_interval"], original["paired_interval"], rtol=0, atol=1e-12
        ):
            raise ValueError("Primary bootstrap changed.")
        result[name] = dict(
            p_two_sided_decimal=exact(original["wins"], original["losses"]), metrics=intervals
        )
    return dict(
        source_kind="simulation",
        post_audit=True,
        sampled_pairs=total,
        bootstrap_resamples=10000,
        selectors_per_block=blocks,
        contrast_minus=result,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--out", type=Path)
    group.add_argument("--check", type=Path)
    args = p.parse_args()
    result = calculate(SOURCE)
    if args.out:
        study.save(args.out, result)
    elif not study.agree(result, json.loads(args.check.read_text())):
        raise SystemExit("Paired supplement differs.")
    print(study.compact(result["contrast_minus"]["fixed"]))
