"""An exploratory, post-study witness for failure of the one-previous-load law.

Use the first eight observations only. Diagnostic inputs are measured
quantities. The hidden response and parameters enter evaluation afterwards.
All lengths and standard deviations are in millimetres.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
from collections import Counter
from pathlib import Path
from statistics import fmean

DATA = Path(__file__).resolve().parents[1] / "benchmarks/spring-v1/relaxation"
PREFIX = ("zero", "high", "zero", "mid", "mount", "reference", "calibrate", "zero")
A, C = 30 / 49, 5 / 49


def witness(records):
    """Difference of cross-products, avoiding division by noisy travel."""
    if tuple(r["action"] for r in records) != PREFIX:
        raise ValueError("Expected the eight original bracket purchases.")
    z0, high, z11, _, mount, spring, standard, z49 = (fmean(r["raw_mm"]) for r in records)
    full = high - z0 - C * (z49 - z0)
    span = standard - z11 - A * (z49 - z0)
    return (spring + mount) * span - 10 * full


def noiseless(tau):
    """Filter load pulses analytically at 41 s and 49 s."""
    if not math.isfinite(tau) or tau <= 0:
        raise ValueError("Time constant must be finite and positive.")
    recent = -math.expm1(-6 / tau)
    z = (
        0.8 * -math.expm1(-20 / tau)
        + 0.4 * math.exp(-20 / tau) * -math.expm1(-5 / tau)
        + 0.8 * math.exp(-30 / tau) * recent
    ) / recent
    x = z * math.exp(-8 / tau)
    return z, x


def moments(t, g, h, z, x):
    """Exact mean and SD conditional on the simulated parameters, for illustration."""
    sigma2 = 0.040**2
    var_t = 0.025**2 + 0.035**2
    var_full = sigma2 * (1 + (1 - C) ** 2 + C**2)
    var_span = 0.030**2 + sigma2 * (1 + 2 * A**2)
    covariance = sigma2 * A * (2 * C - 1)
    slope = z - 0.8 - A * x
    expected_span = 10 * g + h * slope
    var = (var_t + t * t) * var_span + expected_span**2 * var_t + 100 * var_full - 20 * t * covariance
    return h * (t * slope + 10 * C * x), math.sqrt(var)


def recount(path=DATA):
    source = path / "observations.jsonl.gz"
    expected = json.loads((path / "manifest.json").read_bytes())[source.name]
    if hashlib.sha256(source.read_bytes()).hexdigest() != expected:
        raise ValueError("The closed observation archive differs from its manifest.")
    counts, last_actions, labels = {}, {}, Counter()
    with gzip.open(source, "rt", encoding="utf8") as stream:
        for line in stream:
            row = json.loads(line)
            outcome = row["outcomes"]["bracket"]
            readings = [row["readings"][i] for i in outcome["steps"][:8]]
            statistic = witness(readings)
            memory = row["case"]["memory_mm_per_n"]
            if not row["drift"] and row["law"] in ("duration", "persistent"):
                unit = (row["case"]["seed"], row["static"])
                tail = [row["readings"][i]["action"] for i in outcome["steps"][8:]]
                last_actions.setdefault(unit, {})[row["law"]] = tail
                if row["law"] == "persistent" and outcome["drift"] >= 0.5:
                    public = outcome["submission"]["diagnosis"]
                    if public == row["reference"]["truth"]:
                        labels["correct"] += 1
                    elif public == "unresolved":
                        labels["unresolved"] += 1
                    else:
                        labels["incorrect"] += 1
            group = counts.setdefault(row["law"], Counter())
            group["cases"] += 1
            group["positive"] += int(statistic > 0)
            if memory:
                group["same_sign"] += int(statistic * memory > 0)
                group["programmed_positive"] += int(memory > 0)
    z, x = noiseless(12.0)
    mean, sd = moments(10.8, 1.0, 0.18, z, x)
    return dict(
        analysis="exploratory after release",
        source_kind="simulation",
        archive_sha256=expected,
        nominal_12s=dict(
            travel_mm=10.8,
            gain=1.0,
            memory_mm_per_n=0.18,
            state_41_n=z,
            state_49_n=x,
            expected_mm2=mean,
            sd_mm2=sd,
        ),
        counts=counts,
        public_outcome_when_false_drift=labels,
        primary_pairs=len(last_actions),
        changed_last_decision=sum(v["duration"] != v["persistent"] for v in last_actions.values()),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    option = parser.add_mutually_exclusive_group()
    option.add_argument("--out", type=Path)
    option.add_argument("--check", type=Path)
    args = parser.parse_args()
    result = recount()
    if args.check:
        expected = json.loads(args.check.read_bytes())
        for key, value in result["nominal_12s"].items():
            if not math.isclose(value, expected["nominal_12s"][key], rel_tol=1e-12):
                raise SystemExit("Moment mismatch.")
        expected["nominal_12s"] = result["nominal_12s"]
        if result != expected:
            raise SystemExit("Counts or source differ.")
    output = json.dumps(result, indent=2, sort_keys=True, allow_nan=False)
    if args.out:
        with args.out.open("x", encoding="utf8") as handle:
            handle.write(output + "\n")
    print(output)
