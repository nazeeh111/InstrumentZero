#!/usr/bin/env python3
"""Paired study on a frozen protocol. The final answer key never enters a selector."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import importlib.util
import json
import math
import platform
import random
import secrets
import subprocess
from collections import defaultdict
from dataclasses import asdict, replace
from functools import lru_cache
from pathlib import Path
from statistics import fmean

import numpy as np
import scipy
from scipy.stats import binomtest

from instrumentzero.arena.inference import infer
from instrumentzero.arena.policies import choose
from instrumentzero.arena.protocol import LABELS, POLICIES, available
from instrumentzero.arena.scoring import prediction, score, validate_evidence
from instrumentzero.arena.simulator import DEV, HELD, make_case

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = "examples/arena/independent_policy.py"
SOURCES = ["scripts/arena_study.py", "docs/arena/PROTOCOL.md", EXAMPLE, "src/instrumentzero/design.py"] + [
    f"src/instrumentzero/arena/{name}.py"
    for name in ("inference", "mechanics", "policies", "protocol", "scoring", "simulator")
]
SELECTORS = (*POLICIES, "no_separation", "direct")
REORDERED = ("mount", "reference", "high", "high", "zero", "low", "revise", "mid", "calibrate")
FORMAT = "spring-policy-study/1"


def hashes():
    return {path: hashlib.sha256((ROOT / path).read_bytes()).hexdigest() for path in SOURCES}


def compact(row):
    return json.dumps(row, sort_keys=True, separators=(",", ":"), allow_nan=False)


def save(path, row):
    with path.open("x", encoding="utf-8") as out:
        out.write(json.dumps(row, sort_keys=True, indent=2, allow_nan=False) + "\n")


def cases(phase, master, count):
    """Seeds are disjoint across apparatuses, intentionally shared across paired variants."""
    if phase not in ("development", "final") or type(count) is not int or not 1 <= count <= 1000:
        raise ValueError("Invalid study size or phase.")
    n = (len(DEV) if phase == "development" else len(DEV) + len(HELD) + 4 + 3) * count
    low = 0 if phase == "development" else 2**30
    seeds = iter(random.Random(master).sample(range(low, low + 2**30), n))
    for group, names in (("controls", DEV), ("combinations", HELD)):
        for name in names:
            for index in range(count):
                yield group, name, index, make_case(next(seeds), phase, condition=name)
        if phase == "development":
            return
    for name in ("model", "specimen+model", "sensor+model", "mount+model"):
        for index in range(count):
            lab = make_case(next(seeds), phase, "rattle", name)
            tangent = replace(
                lab, kind="standard", condition=name.removesuffix("model").strip("+") or "nominal"
            )
            yield "lab_axis", name, index, lab
            yield "tangent", name, index, tangent
    for name in ("nominal", "specimen", "mount"):
        for index in range(count):
            seed = next(seeds)
            sensor = "+".join(k for k in LABELS if k in (name, "sensor"))
            for static in (0, 1):
                base = make_case(seed, phase, condition=sensor if static else name)
                for drift in (0, 1):
                    for memory in (0, 1):
                        sample = replace(
                            base,
                            kind="history" if drift or memory else "standard",
                            condition=sensor if drift or memory else base.condition,
                            drift_mm=0.20 * drift,
                            memory_mm_per_n=0.18 * memory,
                        )
                        yield f"history_{static}{drift}{memory}", name, index, sample


@lru_cache
def direct():
    spec = importlib.util.spec_from_file_location("direct_policy", ROOT / EXAMPLE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.decide


def evaluate(case, selectors):
    """Share identical readings once. Each procedure sees only its own history."""
    readings, lookup, outcomes = [], {}, {}
    for name in selectors:
        records, indices = [], []
        while True:
            choices = available(records, case.gauges)
            if name == "direct":
                # Isolate mutable observations of the trusted example from the scorer.
                next_step = direct()(json.loads(compact(records)), list(choices))
                if isinstance(next_step, dict):
                    answer = next_step
                    break
            else:
                if name == "reordered":
                    next_step = REORDERED[len(records)] if len(records) < len(REORDERED) else None
                else:
                    ablated = name == "no_separation"
                    next_step = choose(
                        records, choices, "contrast" if ablated else name, separate=not ablated
                    )[0]
                if next_step is None:
                    answer = prediction(infer(records).estimate())
                    break
            if next_step not in choices:
                raise ValueError(f"{name} selected an unavailable action")
            measurement = case.read(next_step, records)
            key = compact(measurement)
            if key not in lookup:
                lookup[key] = len(readings)
                readings.append(measurement)
            indices.append(lookup[key])
            records.append(measurement)
        validate_evidence(answer, records)
        outcomes[name] = dict(
            steps=indices,
            submission=answer,
            residual_rejection=bool(infer(records).bad_fit) if name != "direct" else None,
        )
    return dict(readings=readings, outcomes=outcomes, case=asdict(case), reference=case.truth())


def metrics(row, name):
    run = row["outcomes"][name]
    answer = run["submission"]
    data = [row["readings"][i] for i in run["steps"]]
    result = score(answer, row["reference"])
    k = answer["stiffness_n_m"]
    applicable = result["truth"] != "unresolved"
    emitted = k is not None and applicable
    ref = result["reference"]["stiffness_n_m"]
    actual = result["stiffness_n_m"]
    confidence = answer["confidence"] if answer["diagnosis"] != "unresolved" else None
    return dict(
        correct=int(result["correct"]),
        abstain=int(answer["diagnosis"] == "unresolved"),
        false_confident=int(result["false_confident"]),
        confident=int(answer["confidence"] >= 0.90),
        confidence=confidence,
        eligible=int(applicable),
        estimated=int(emitted),
        error=result["relative_error"],
        covered=int(bool(result["interval_covered"])),
        ref_error=abs(k / ref - 1) if emitted else None,
        reference_gap=abs(ref / actual - 1) if applicable else None,
        width=result["relative_width"],
        alarms=int("model" in answer["diagnosis"]),
        residual_rejection=run["residual_rejection"],
        seconds=sum(r["cost_s"] for r in data),
        readings=sum(r["value_mm"] is not None for r in data),
        revisions=sum(r["action"] == "revise" for r in data),
        score=result["score"],
    )


def average(values):
    values = [x for x in values if x is not None]
    return fmean(values) if values else None


def ratio(a, b):
    return a / b if b else None


def summarize(rows):
    def total(key):
        return sum(x[key] for x in rows)

    n = len(rows)
    errors = [x["error"] for x in rows if x["estimated"]]
    bright = [x for x in rows if x["confidence"] is not None]
    bins = []
    for low, high in [(0, 0.65), (0.65, 0.8), (0.8, 0.9), (0.9, 1.01)]:
        portion = [x for x in bright if low <= x["confidence"] < high]
        bins.append(
            dict(
                low=low,
                n=len(portion),
                accuracy=average(x["correct"] for x in portion),
                reported=average(x["confidence"] for x in portion),
            )
        )
    return dict(
        n=n,
        correct=total("correct"),
        accuracy=total("correct") / n,
        abstentions=total("abstain"),
        abstention_rate=total("abstain") / n,
        false_confident=total("false_confident"),
        confident=total("confident"),
        false_confident_rate=total("false_confident") / n,
        error_if_confident=ratio(total("false_confident"), total("confident")),
        confidence_bins=bins,
        support_mse=average((x["confidence"] - x["correct"]) ** 2 for x in bright),
        eligible=total("eligible"),
        estimates=len(errors),
        covered=total("covered"),
        mean_absolute_relative_error=average(errors),
        relative_rmse=math.sqrt(fmean(z * z for z in errors)) if errors else None,
        relative_error_vs_readout=average(x["ref_error"] for x in rows),
        readout_mean_relative_error=average(x["reference_gap"] for x in rows),
        coverage=ratio(total("covered"), len(errors)),
        covered_per_eligible=ratio(total("covered"), total("eligible")),
        model_alarm_rate=total("alarms") / n,
        **{
            key: average(x[key] for x in rows)
            for key in ("seconds", "readings", "revisions", "score", "width", "residual_rejection")
        },
    )


def compare(pairs):
    """One independent case per row within stratum. Resample paired differences."""
    rng = np.random.default_rng(72387)
    delta = np.zeros(10000)
    table = {}
    for name in sorted(pairs):
        diffs = np.array(pairs[name], dtype=float)
        table[name] = dict(n=len(diffs), wins=int((diffs == 1).sum()), losses=int((diffs == -1).sum()))
        delta += rng.choice(diffs, (len(delta), len(diffs))).sum(axis=1)
    n = sum(x["n"] for x in table.values())
    wins = sum(x["wins"] for x in table.values())
    losses = sum(x["losses"] for x in table.values())
    return dict(
        n=n,
        by_stratum=table,
        wins=wins,
        losses=losses,
        ties=n - wins - losses,
        difference=(wins - losses) / n,
        paired_interval=np.quantile(delta / n, [0.025, 0.975]).tolist(),
        p_two_sided=binomtest(wins, wins + losses).pvalue if wins + losses else 1.0,
    )


def report(rows):
    grouped = defaultdict(lambda: defaultdict(list))
    strata = defaultdict(lambda: defaultdict(list))
    stiffness = defaultdict(lambda: defaultdict(list))
    paired = defaultdict(lambda: defaultdict(list))
    for row in rows:
        group, name = row["block"], row["stratum"]
        values = {k: metrics(row, k) for k in row["outcomes"]}
        for method, item in values.items():
            grouped[group][method].append(item)
            strata[f"{group}/{name}"][method].append(item)
            if group in ("tangent", "lab_axis"):
                k = row["reference"]["stiffness_n_m"]
                band = "below75" if k < 75 else ("above85" if k > 85 else "75to85")
                stiffness[f"{group}/{band}"][method].append(item)
            if group == "combinations" and method != "contrast":
                paired[method][name].append(values["contrast"]["correct"] - item["correct"])

    def aggregate(mapping):
        return {b: {name: summarize(items) for name, items in group.items()} for b, group in mapping.items()}

    return dict(
        source_kind="simulation",
        blocks=aggregate(grouped),
        strata=aggregate(strata),
        direction_by_stiffness=aggregate(stiffness),
        contrast_minus={key: compare(value) for key, value in paired.items()},
    )


def selections(block):
    return SELECTORS + ("reordered",) if block.startswith("history_") else SELECTORS


def write_study(output, phase, master, count):
    output.mkdir(parents=True, exist_ok=False)
    plan = dict(
        schema=FORMAT,
        source_kind="simulation",
        phase=phase,
        master_seed=master,
        count=count,
        source_sha256=hashes(),
        selectors=list(SELECTORS),
        python=platform.python_version(),
        numpy=np.__version__,
        scipy=scipy.__version__,
        revision=subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
    )
    save(output / "plan.json", plan)
    total = 0
    with (output / "observations.jsonl.gz").open("xb") as stream:
        with gzip.GzipFile(filename="", mode="wb", fileobj=stream, mtime=0, compresslevel=6) as data:
            for index, (block, stratum, rep, case) in enumerate(cases(phase, master, count)):
                try:
                    trial = evaluate(case, selections(block))
                except Exception as exc:
                    save(
                        output / "failed.json",
                        dict(block=block, stratum=stratum, index=rep, exception=type(exc).__name__),
                    )
                    raise
                record = dict(block=block, stratum=stratum, replicate=rep, **trial)
                total += len(trial["outcomes"])
                data.write((compact(record) + "\n").encode())
                if (index + 1) % 100 == 0:
                    print(f"Recorded {index + 1} apparatus variants, {total} policy runs", flush=True)
    results = report(load_rows(output))
    results.update(policy_runs=total, failures=0)
    save(output / "results.json", results)
    save(
        output / "manifest.json",
        {
            name: hashlib.sha256((output / name).read_bytes()).hexdigest()
            for name in ("plan.json", "observations.jsonl.gz", "results.json")
        },
    )
    return results


def load_rows(directory):
    with gzip.open(directory / "observations.jsonl.gz", "rt", encoding="utf-8") as data:
        for line in data:
            yield json.loads(line)


def require(check, message):
    if not check:
        raise ValueError(message)


def agree(a, b):
    if isinstance(a, dict):
        return isinstance(b, dict) and set(a) == set(b) and all(agree(a[k], b[k]) for k in a)
    if isinstance(a, list):
        return (
            isinstance(b, list) and len(a) == len(b) and all(agree(x, y) for x, y in zip(a, b, strict=True))
        )
    if isinstance(a, float):
        return type(b) in (int, float) and math.isclose(a, b, rel_tol=1e-7, abs_tol=1e-9)
    return type(a) is type(b) and a == b


def verify(directory, *, rerun=False):
    """Reconstruct the declared draws, observations, metrics and optionally every policy choice."""
    manifest = json.loads((directory / "manifest.json").read_text())
    for name in ("plan.json", "observations.jsonl.gz", "results.json"):
        require(
            hashlib.sha256((directory / name).read_bytes()).hexdigest() == manifest[name],
            f"{name} checksum mismatch",
        )
    plan = json.loads((directory / "plan.json").read_text())
    require(
        plan["schema"] == FORMAT and plan["source_sha256"] == hashes(),
        "Method source changed. Use the frozen revision.",
    )
    sequence = cases(plan["phase"], plan["master_seed"], plan["count"])
    count = 0
    for row, expected in zip(load_rows(directory), sequence, strict=True):
        block, stratum, rep, case = expected
        require(
            (row["block"], row["stratum"], row["replicate"]) == (block, stratum, rep), "Unexpected stratum"
        )
        require(
            agree(asdict(case), row["case"]) and agree(case.truth(), row["reference"]),
            "Case or reference changed",
        )
        require(set(row["outcomes"]) == set(selections(block)), "Policy missing")
        indices = set()
        for entry in row["outcomes"].values():
            history = []
            for ix in entry["steps"]:
                require(type(ix) is int and 0 <= ix < len(row["readings"]), "Invalid observation index")
                indices.add(ix)
                record = row["readings"][ix]
                require(agree(case.read(record["action"], history), record), "Observed sensor draw changed")
                history.append(record)
            validate_evidence(entry["submission"], history)
            count += 1
        require(len(indices) == len(row["readings"]), "Unused observations")
        if rerun:
            fresh = evaluate(case, selections(block))
            require(
                all(agree(fresh[k], row[k]) for k in fresh),
                f"Policy replay differs in {block}/{stratum}/{rep}",
            )
    result = report(load_rows(directory))
    result.update(policy_runs=count, failures=0)
    require(agree(result, json.loads((directory / "results.json").read_text())), "Summary mismatch")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--verify", type=Path)
    mode.add_argument("--develop", type=Path)
    mode.add_argument("--final", type=Path)
    parser.add_argument("--rerun", action="store_true")
    args = parser.parse_args()
    if args.verify:
        result = verify(args.verify, rerun=args.rerun)
    elif args.final:
        if subprocess.check_output(["git", "status", "--porcelain", "--", *SOURCES], cwd=ROOT):
            raise SystemExit("Freeze the listed methods at a Git revision before drawing final seeds.")
        result = write_study(args.final, "final", secrets.randbits(63), 100)
    else:
        result = write_study(args.develop, "development", 506079, 20)
    print(
        compact(
            dict(
                runs=result["policy_runs"],
                failures=result["failures"],
                contrast_minus_fixed=result["contrast_minus"].get("fixed"),
            )
        )
    )


if __name__ == "__main__":
    main()
