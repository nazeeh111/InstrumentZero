"""Read-only, standard-library cross-check of the retained simulation tables.

This reader never executes a selector or the sensor generator. It recomputes
labels, costs, coverage and accuracy from the released rows. Use the study
runners to regenerate the actual design choices and the raw sensor draws.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import math
from collections import Counter, defaultdict
from pathlib import Path
from statistics import fmean

from verify_recovery import check as check_recovery

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "benchmarks/spring-v1"
COST = {"zero": 5, "low": 5, "mid": 5, "high": 6, "calibrate": 8, "reference": 11, "mount": 9, "revise": 4}
FORCE = {
    "zero": 0,
    "low": 0.2,
    "mid": 0.4,
    "high": 0.8,
    "calibrate": None,
    "reference": 0.8,
    "mount": 0.8,
    "revise": None,
}
CHANNELS = ("specimen", "sensor", "mount", "model")


def require(test, reason):
    if not test:
        raise ValueError(reason)


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def same(x, y):
    return math.isclose(x, y, abs_tol=1e-9, rel_tol=1e-9)


def inspect_case(row):
    params = row.get("case", row.get("hidden"))
    c = params["compliance"]
    flags = (
        abs(c - 12.5) > 0.5,
        abs(params["gain"] - 1) > 0.01
        or abs(params["bias"]) > 0.05
        or params["drift_mm"] != 0
        or params["memory_mm_per_n"] != 0,
        abs(params["mount"] - 1) > 0.5,
        params["quadratic"] != 0 or params["kind"] == "rattle",
    )
    label = "+".join(k for k, v in zip(CHANNELS, flags, strict=True) if v) or "nominal"
    if (c, params["mount"]) in ((14, 1), (12.5, 2.5)) and params["gain"] == 1 and params["bias"] == 0:
        label = "unresolved"
    reference = row["reference"]
    require(label == reference["truth"] == params["condition"], "Adjudicated label differs from mechanism")
    require(
        reference["source_kind"] == "simulation" and same(1000 / c, reference["stiffness_n_m"]),
        "Invalid target",
    )
    gauge = reference["reference"]
    z, a, b = map(fmean, gauge["raw_mm"])
    require(same(400 / (-3 * z + 4 * a - b), gauge["stiffness_n_m"]), "Invalid independent simulated reading")
    return params["seed"], label, 1000 / c


def inspect_path(records):
    t = 0
    revised = False
    for r in records:
        key = r["action"]
        t += COST[key]
        require(r["cost_s"] == COST[key] and t == r["end_s"] and t <= 60, "Budget or time mismatch")
        require(r["force_n"] == FORCE[key] and r["calibration_version"] == "sim-arc-v1", "Setting mismatch")
        if key == "revise":
            require(not revised and r["raw_mm"] == [] and r["value_mm"] is None, "Invalid revision")
            revised = True
        else:
            require(len(r["raw_mm"]) == 4 and same(fmean(r["raw_mm"]), r["value_mm"]), "Raw mean mismatch")
    return t


def add(counts, answer, truth, stiffness, seconds):
    label = answer["diagnosis"]
    k = answer["stiffness_n_m"]
    correct = label == truth and (truth != "unresolved" or k is None)
    counts.update(n=1, correct=int(correct), seconds=seconds, abstentions=int(label == "unresolved"))
    if answer["confidence"] >= 0.9:
        counts.update(confident=1, false_confident=int(not correct))
    if k is not None:
        require(truth != "unresolved", "A twin was assigned stiffness")
        lo, hi = answer["interval_n_m"]
        counts.update(estimates=1, covered=int(lo <= stiffness <= hi), sum_sq=(k / stiffness - 1) ** 2)


def check_group(folder):
    path = BASE / folder
    manifest = read(path / "manifest.json")
    for name in ("plan.json", "observations.jsonl.gz", "results.json"):
        require(
            hashlib.sha256((path / name).read_bytes()).hexdigest() == manifest[name],
            f"Changed {folder}/{name}",
        )
    plan = read(path / "plan.json")
    for name, pin in plan["source_sha256"].items():
        file = (ROOT / name).resolve()
        require(file.is_relative_to(ROOT) and file.suffix in (".py", ".md", ".json"), "Unexpected input path")
        require(hashlib.sha256(file.read_bytes()).hexdigest() == pin, f"Source drift in {name}")
    results = read(path / "results.json")
    groups = defaultdict(Counter)
    seeds = set()
    matrix = Counter()
    joint = Counter()
    # Exploratory cutoffs at the lower quarter of each designed magnitude range.
    weak = {"drift": 0.125, "memory": 0.1125}
    with gzip.open(path / "observations.jsonl.gz", "rt", encoding="utf8") as data:
        for count, line in enumerate(data, 1):
            row = json.loads(line)
            seed, truth, k = inspect_case(row)
            seeds.add(seed)
            if folder == "mechanisms":
                matrix["seconds"] += inspect_path(row["records"])
                actual_bits = called_bits = 0
                for name, actual in (
                    ("drift", row["hidden"]["drift_mm"]),
                    ("memory", row["hidden"]["memory_mm_per_n"]),
                ):
                    p = row["probability"][name]
                    require(0 <= p <= 1, "Invalid probability")
                    called = p >= 0.5
                    actual_bits = 2 * actual_bits + bool(actual)
                    called_bits = 2 * called_bits + called
                    matrix[name, "brier"] += (p - bool(actual)) ** 2
                    if 0 < abs(actual) < weak[name]:
                        matrix[name, "weak_n"] += 1
                        matrix[name, "weak_hits"] += called
                    matrix[name, ("t" if called == bool(actual) else "f") + ("p" if called else "n")] += 1
                joint[actual_bits, called_bits] += 1
                matrix["joint"] += actual_bits == called_bits
                continue
            if folder == "drift":
                require(
                    row["outcomes"]["bracket"]["steps"] == row["outcomes"]["static_refit"]["steps"],
                    "Refit mismatch",
                )
            for selector, run in row["outcomes"].items():
                readings = [row["readings"][idx] for idx in run["steps"]]
                spent = inspect_path(readings)
                add(groups[row["block"], selector], run["submission"], truth, k, spent)
    if folder == "mechanisms":
        for name in ("drift", "memory"):
            counts = results["methods"]["bracket"][name]
            for tag in ("tp", "tn", "fp", "fn"):
                require(matrix[name, tag] == counts[tag], "Mechanism table mismatch")
            require(
                counts["tp"] + counts["fn"] == counts["tn"] + counts["fp"] == count // 2, "Unbalanced test"
            )
            require(same(matrix[name, "brier"] / count, counts["brier"]), "Probability loss mismatch")
            print(f"{name} in lowest amplitude band: {matrix[name, 'weak_hits']}/{matrix[name, 'weak_n']}")
        print("Rows = actual, columns = called. Order: neither, memory, drift, both.")
        for i in range(4):
            values = [joint[i, j] for j in range(4)]
            require(sum(values) == count // 4, "Imbalanced combination of mechanisms")
            print(" ".join(f"{n:4d}" for n in values))
        require(same(matrix["seconds"] / count, results["mean_simulated_seconds"]), "Time mismatch")
        require(matrix["joint"] == results["methods"]["bracket"]["joint_correct"], "Joint accuracy mismatch")
        require(len(seeds) == results["independent_apparatuses"], "Apparatus count mismatch")
    else:
        require(sum(item["n"] for item in groups.values()) == results["policy_runs"], "Incomplete scores")
        for (block, selector), stats in groups.items():
            reported = results["blocks"][block][selector]
            for field in (
                "n",
                "correct",
                "abstentions",
                "confident",
                "false_confident",
                "estimates",
                "covered",
            ):
                require(stats[field] == reported[field], f"{folder}/{block}/{selector}: {field} differs")
            require(same(stats["seconds"] / stats["n"], reported["seconds"]), "Time mismatch")
            if stats["estimates"]:
                require(
                    same(math.sqrt(stats["sum_sq"] / stats["estimates"]), reported["relative_rmse"]),
                    "RMSE mismatch",
                )
            else:
                require(reported["relative_rmse"] is None, "Missing estimates should not receive zero error")
    print(f"{folder:<12} {count:>5} simulated variants from {len(seeds):>4} distinct apparatus draws")
    return seeds


def main():
    seen = set()
    for name in ("development", "final", "drift", "mechanisms"):
        seeds = check_group(name)
        require(seeds.isdisjoint(seen), "Overlapping apparatus seeds across studies")
        seen.update(seeds)
    recovery = check_recovery()
    print(
        f"Verified the unchanged {recovery['unchanged_prefix']}-row recovery prefix. Simulation checks passed."
    )


if __name__ == "__main__":
    main()
