"""Independent checks of the retained load-memory simulations with the Python standard library.

Reconstruct each held force as a piecewise-constant input. Rebuild the
Gaussian draws without importing the estimator or the simulation package.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import math
import random
from collections import Counter, defaultdict
from itertools import product
from statistics import fmean

from check_spring import BASE, ROOT, add, inspect_case, inspect_path, read, require, same

LEVELS = {"none": (), "previous": (), "duration": (12,), "persistent": (12,), "two_rates": (2, 30)}
SD = {
    "zero": 0.04,
    "low": 0.04,
    "mid": 0.04,
    "high": 0.04,
    "calibrate": 0.03,
    "mount": 0.025,
    "reference": 0.035,
}
BRACKET = ("zero", "high", "zero", "mid", "mount", "reference", "calibrate", "zero")
ALTERNATIVE = ("zero", "mount", "reference", "calibrate", "mid", "zero", "zero", "high")
SCHEDULES = {"bracket": BRACKET, "order_only": ALTERNATIVE, "fit_only": BRACKET, "decay": ALTERNATIVE}


def equivalent_load(pulses, tau, time):
    """Integrate F(t) exp(t/tau) by differencing the antiderivative at pulse boundaries."""
    numerator = math.fsum(f * (math.exp(b / tau) - math.exp(a / tau)) for a, b, f in pulses)
    return numerator / (math.exp(time / tau) - math.exp((time - 6) / tau))


def zero_equivalence(tau, memory=0.18):
    x = equivalent_load([(5, 11, 0.8), (16, 21, 0.4), (21, 30, 0.8), (30, 41, 0.8)], tau, 49)
    return x, memory * x * 60 / 49, 1 - (11 / 49) * x / 0.8


def samples(path, params, law):
    pulses, occurrence = [], Counter()
    for row in path:
        key = row["action"]
        if key == "revise":
            continue
        t, duration = row["end_s"], row["cost_s"]
        f = row["force_n"] or 0.0
        spring = f * params["compliance"] + f * f * params["quadratic"]
        base = f * params["mount"]
        if key == "mount":
            mean = base
        elif key == "reference":
            mean = spring
        else:
            old = pulses[-1][2] if pulses else 0.0
            active = pulses[-1:] if law == "duration" else pulses
            times = LEVELS[law]
            x = fmean(equivalent_load(active, tau, t - duration) for tau in times) if times else old
            mean = params["bias"] + params["gain"] * (10 if key == "calibrate" else spring + base)
            mean += params["drift_mm"] * (t - duration) / 60 + params["memory_mm_per_n"] * x
        noise = random.Random(f"sim-arc-v1/{params['phase']}/{params['seed']}/read/{key}/{occurrence[key]}")
        for raw in row["raw_mm"]:
            require(abs(raw - (mean + noise.gauss(0, 2 * SD[key]))) < 1e-11, "Simulated sample differs")
        require(row["sigma_mm"] == SD[key], "Readout uncertainty differs")
        occurrence[key] += 1
        pulses.append((t - duration, t, f))


def check(folder, prior=()):
    path = BASE / folder
    plan = read(path / "plan.json")
    manifest = read(path / "manifest.json")
    for name in ("plan.json", "observations.jsonl.gz", "results.json"):
        require(
            hashlib.sha256((path / name).read_bytes()).hexdigest() == manifest[name], "File changed: " + name
        )
    for name, expected in plan["source_sha256"].items():
        file = (ROOT / name).resolve()
        require(file.is_relative_to(ROOT) and file.suffix in (".py", ".md", ".json"), "Unexpected path")
        require(hashlib.sha256(file.read_bytes()).hexdigest() == expected, "Source changed: " + name)
    published = read(path / "results.json")
    counts = defaultdict(Counter)
    cells = set()
    seeds, grouped = {}, {}
    with gzip.open(path / "observations.jsonl.gz", "rt", encoding="utf8") as f:
        for line in f:
            row = json.loads(line)
            seed, label, stiffness = inspect_case(row)
            rig = (row["background"], row["index"])
            law, d, s = row["law"], row["drift"], row["static"]
            cell = (rig, law, d, s)
            require(cell not in cells and seeds.setdefault(rig, seed) == seed, "Invalid pairing")
            cells.add(cell)
            p = row["case"]
            require(p["phase"] == plan["phase"] and bool(p["drift_mm"]) == d, "Phase or drift mismatch")
            require(bool(p["memory_mm_per_n"]) == (law != "none"), "Memory status mismatch")
            require(
                tuple(p["decay_times"]) == LEVELS[law] and p["inherit"] == (law != "duration"), "Law mismatch"
            )
            require((abs(p["gain"] - 1) > 0.01) == s, "Gain switch mismatch")
            constant = (p["compliance"], p["mount"], p["quadratic"], row["reference"]["reference"])
            require(grouped.setdefault(rig, constant) == constant, "Apparatus changed")
            for k, v in (("drift_mm", d), ("memory_mm_per_n", law != "none"), ("bias", s), ("gain", s)):
                key = (rig, k, v)
                require(grouped.setdefault(key, p[k]) == p[k], "Unpaired amplitude")
            require(set(row["outcomes"]) == set(SCHEDULES), "Missing procedure")
            for method, outcome in row["outcomes"].items():
                records = [row["readings"][i] for i in outcome["steps"]]
                require(tuple(r["action"] for r in records[:8]) == SCHEDULES[method], "Order mismatch")
                spent = inspect_path(records)
                samples(records, p, law)
                c = counts[law, method]
                add(c, outcome["submission"], label, stiffness, spent)
                call, memory = outcome["drift"] >= 0.5, outcome["memory"] >= 0.5
                c["drift_tp" if d else "drift_fp"] += call
                c["memory_calls"] += memory
                c["joint_correct"] += call == d and memory == (law != "none")
                c["drift_brier"] += (outcome["drift"] - d) ** 2
                c["memory_brier"] += (outcome["memory"] - (law != "none")) ** 2

    expected_units = (8 if plan["phase"] == "final" else 4) * plan["per_background"]
    require(
        expected_units == len(seeds) == len(set(seeds.values())) == published["apparatuses"],
        "Rig count mismatch",
    )
    require(set(seeds.values()).isdisjoint(prior), "Repeated study seed")
    require(cells == set(product(seeds, LEVELS, (False, True), (False, True))), "Incomplete factorial")
    require(
        len(cells) == published["variants"] and len(cells) * len(SCHEDULES) == published["runs"],
        "Invalid count",
    )
    for (law, method), stats in counts.items():
        target = published["groups"][law][method]
        for key in (
            "n",
            "correct",
            "confident",
            "abstentions",
            "false_confident",
            "estimates",
            "covered",
            "drift_tp",
            "drift_fp",
            "joint_correct",
            "memory_calls",
        ):
            require(stats[key] == target[key], f"Mismatch in {law}/{method}/{key}")
        for key in ("seconds", "drift_brier", "memory_brier"):
            require(same(stats[key] / stats["n"], target[key]), f"Mismatch in {key}")
        require(stats["n"] // 2 == target["n_drift_on"] == target["n_drift_off"], "Bad denominators")
        if stats["estimates"]:
            require(
                same(math.sqrt(stats["sum_sq"] / stats["estimates"]), target["relative_rmse"]),
                "RMSE mismatch",
            )
        else:
            require(target["relative_rmse"] is None, "Missing estimates")
    u, v = (counts[law, "bracket"]["drift_fp"] for law in ("persistent", "duration"))
    denominator = 2 * len(seeds)
    diff = (u - v) / denominator
    require(same(diff, published["primary"]["difference"]), "Primary contrast mismatch")
    print(f"Memory test   {len(cells)} variants, {len(seeds)} apparatuses, {published['runs']} runs")
    print(f"False drift calls with persistence {u}/{denominator}, duration control {v}/{denominator}.")
    return set(seeds.values())


if __name__ == "__main__":
    print("Time constant (s), state (N), apparent drift (mm/min), remaining fraction of memory")
    for time in (4, 8, 12, 18, 36):
        print(time, *[round(v, 6) for v in zero_equivalence(time)])
    check("relaxation")
