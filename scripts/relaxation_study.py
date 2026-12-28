"""Paired test of a changing residual response. Policies only get observations and actions."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import platform
import random
import secrets
import subprocess
from collections import defaultdict
from dataclasses import asdict
from pathlib import Path

import arena_study as first
import numpy as np
import optical_specificity as earlier
import scipy

from instrumentzero.arena import bracket, decay
from instrumentzero.arena.conditions import with_history
from instrumentzero.arena.protocol import available
from instrumentzero.arena.scenarios import BACKGROUNDS, factorial_case
from instrumentzero.arena.scoring import prediction, validate_evidence

ROOT = first.ROOT
PREVIOUS = "benchmarks/spring-v1/mechanisms/plan.json"
SOURCES = earlier.SOURCES + [
    PREVIOUS,
    "docs/arena/RELAXATION.md",
    "src/instrumentzero/arena/conditions.py",
    "src/instrumentzero/arena/kernel.py",
    "src/instrumentzero/arena/decay.py",
    "scripts/design_order.py",
    "scripts/relaxation_study.py",
]
LAWS = {
    "none": ((), True),
    "previous": ((), True),
    "duration": ((12.0,), False),
    "persistent": ((12.0,), True),
    "two_rates": ((2.0, 30.0), True),
}
METHODS = {
    "bracket": (bracket.SCHEDULE, False),
    "order_only": (decay.ORDER, False),
    "fit_only": (bracket.SCHEDULE, True),
    "decay": (decay.ORDER, True),
}
SCHEMA = "spring-relaxation/1"
N = 20
DEV_BACKGROUNDS = ("nominal", "specimen", "mount", "model")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def hashes():
    return {p: sha(ROOT / p) for p in SOURCES}


def draw(master, n, phase):
    if type(n) is not int or not 0 < n <= 100 or phase not in ("development", "final"):
        raise ValueError("Invalid phase or sample count.")
    used = set()
    for name, fn in ((earlier.followup.FIRST, first.cases), (earlier.SECOND, earlier.followup.variants)):
        plan = json.loads((ROOT / name).read_bytes())
        used.update(c.seed for *_, c in fn("final", plan["master_seed"], plan["count"]))
    previous = json.loads((ROOT / PREVIOUS).read_bytes())
    used.update(c.seed for *_, c in earlier.draw(previous["master_seed"], previous["per_background"]))
    rng = random.Random(master)
    lo = 2**30 if phase == "final" else 0
    backgrounds = BACKGROUNDS if phase == "final" else DEV_BACKGROUNDS
    for background in backgrounds:
        for index in range(n):
            seed = rng.randrange(lo, lo + 2**30)
            while seed in used:
                seed = rng.randrange(lo, lo + 2**30)
            used.add(seed)
            for static in (False, True):
                for drift in (False, True):
                    for law, (times, carry) in LAWS.items():
                        base = factorial_case(seed, phase, background, (static, drift, law != "none"))
                        yield background, index, static, drift, law, with_history(base, times, carry)


def evaluate(item):
    background, index, static, drift, law, case = item
    readings, indices, outcomes = [], {}, {}
    for name, (order, average) in METHODS.items():
        records, steps = [], []
        fitted = None
        while True:
            choices = available(records, True)
            # Both selectors have the same eight-action multiset. The two
            # alternate orders are controlled interventions on the prefix.
            if len(records) < len(order):
                action = order[len(records)]
            else:
                if fitted is None:
                    fitted = decay.fit(records) if average else bracket._fit(records)
                if average:
                    action = decay.choose(records, choices, fitted, order=order)[0]
                else:
                    action = bracket.choose(records, choices, fitted)[0]
            if action is None:
                break
            first.require(action in choices, "Policy chose an unavailable action")
            row = case.read(action, records)
            key = first.compact(row)
            if key not in indices:
                indices[key] = len(readings)
                readings.append(row)
            steps.append(indices[key])
            records.append(row)
            if action != "revise":
                fitted = None
        result = fitted.estimate(records) if average else bracket.estimate(records, fitted)
        answer = prediction(result)
        validate_evidence(answer, records)
        outcomes[name] = dict(
            steps=steps,
            submission=answer,
            residual_rejection=result["residual_rejection"],
            drift=result["drift_probability"],
            memory=result["memory_probability"],
        )
    return dict(
        background=background,
        index=index,
        static=static,
        drift=drift,
        law=law,
        case=json.loads(first.compact(asdict(case))),
        reference=case.truth(),
        readings=readings,
        outcomes=outcomes,
    )


def paired(x):
    """x has one paired difference per apparatus, indexed by background then draw."""
    rng = np.random.default_rng(98253)
    mean = np.zeros(10000)
    for group in x:
        mean += rng.choice(group, (len(mean), len(group))).mean(axis=1) / len(x)
    return dict(difference=float(x.mean()), interval=np.quantile(mean, [0.025, 0.975]).tolist())


def analyze(rows, n, phase):
    backgrounds = BACKGROUNDS if phase == "final" else DEV_BACKGROUNDS
    by_group = defaultdict(list)
    seen = set()
    units = {}
    for row in rows:
        key = (row["background"], row["index"], row["static"], row["drift"], row["law"])
        first.require(
            key not in seen and set(row["outcomes"]) == METHODS.keys(), "Repeated case or missing method"
        )
        seen.add(key)
        unit = key[:2]
        seed = row["case"]["seed"]
        first.require(units.setdefault(unit, seed) == seed, "Inconsistent pairing")
        for method in METHODS:
            fields = first.metrics(row, method)
            out = row["outcomes"][method]
            pd, pm = out["drift"], out["memory"]
            first.require(0 <= pd <= 1 and 0 <= pm <= 1, "Invalid probability")
            by_group[method, row["law"]].append(
                dict(
                    **fields,
                    unit=unit,
                    static=key[2],
                    drift=key[3],
                    drift_call=pd >= 0.5,
                    memory_call=pm >= 0.5,
                    drift_loss=(pd - key[3]) ** 2,
                    memory_loss=(pm - (key[4] != "none")) ** 2,
                )
            )
    expected = {
        (b, j, s, d, k)
        for b in backgrounds
        for j in range(n)
        for s in (False, True)
        for d in (False, True)
        for k in LAWS
    }
    first.require(seen == expected and len(set(units.values())) == len(units), "Bad factorial design")
    summary = {}
    rates = {}
    for (method, law), items in by_group.items():
        items.sort(key=lambda r: (backgrounds.index(r["unit"][0]), r["unit"][1], r["static"], r["drift"]))
        calls = np.array([r["drift_call"] for r in items]).reshape(len(backgrounds), n, 2, 2)
        memory = np.array([r["memory_call"] for r in items]).reshape(calls.shape)
        accuracy = np.array([r["correct"] for r in items]).reshape(calls.shape)
        first.require(len(items) == 4 * len(units), "Incomplete group")
        joint = (calls == np.array([False, True])) & (memory == (law != "none"))
        summary.setdefault(law, {})[method] = dict(
            **first.summarize(items),
            drift_fp=int(calls[..., 0].sum()),
            drift_tp=int(calls[..., 1].sum()),
            n_drift_off=int(calls[..., 0].size),
            n_drift_on=int(calls[..., 1].size),
            memory_calls=int(memory.sum()),
            joint_correct=int(joint.sum()),
            drift_brier=first.average(r["drift_loss"] for r in items),
            memory_brier=first.average(r["memory_loss"] for r in items),
        )
        rates[method, law] = dict(
            false_drift=calls[..., 0].mean(axis=2),
            detected_drift=calls[..., 1].mean(axis=2),
            joint=joint.mean(axis=(2, 3)),
            exact=accuracy.mean(axis=(2, 3)),
        )

    def difference(left, right):
        return {k: paired(rates[left][k] - rates[right][k]) for k in rates[left]}

    return dict(
        source_kind="simulation",
        apparatuses=len(units),
        variants=len(seen),
        runs=len(seen) * len(METHODS),
        primary=difference(("bracket", "persistent"), ("bracket", "duration"))["false_drift"],
        changes_from_bracket={
            law: {m: difference((m, law), ("bracket", law)) for m in METHODS if m != "bracket"}
            for law in LAWS
        },
        groups=summary,
    )


def write_run(out, master, n, phase):
    out.mkdir(parents=True, exist_ok=False)
    plan = dict(
        schema=SCHEMA,
        source_kind="simulation",
        phase=phase,
        master_seed=master,
        per_background=n,
        methods=list(METHODS),
        laws=list(LAWS),
        source_sha256=hashes(),
        revision=subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        python=platform.python_version(),
        numpy=np.__version__,
        scipy=scipy.__version__,
    )
    first.save(out / "plan.json", plan)
    with gzip.open(out / "observations.jsonl.gz", "xb", compresslevel=5) as stream:
        for i, item in enumerate(draw(master, n, phase)):
            try:
                data = evaluate(item)
                stream.write((first.compact(data) + "\n").encode())
            except Exception as exc:
                first.save(
                    out / "failed.json", dict(position=i, condition=item[:-1], error=type(exc).__name__)
                )
                raise
            if (i + 1) % 200 == 0:
                print("Recorded", i + 1, "variants", flush=True)
    result = analyze(first.load_rows(out), n, phase)
    first.save(out / "results.json", result)
    first.save(
        out / "manifest.json",
        {p: sha(out / p) for p in ("plan.json", "observations.jsonl.gz", "results.json")},
    )
    return result


def verify(out, rerun=False):
    plan = json.loads((out / "plan.json").read_bytes())
    manifest = json.loads((out / "manifest.json").read_bytes())
    for name in ("plan.json", "observations.jsonl.gz", "results.json"):
        first.require(manifest[name] == sha(out / name), "Changed " + name)
    first.require(
        plan["schema"] == SCHEMA
        and plan["source_sha256"] == hashes()
        and plan["methods"] == list(METHODS)
        and plan["laws"] == list(LAWS),
        "Study method mismatch",
    )
    n = plan["per_background"]
    expected = draw(plan["master_seed"], n, plan["phase"])
    for i, (row, item) in enumerate(zip(first.load_rows(out), expected, strict=True)):
        case = item[-1]
        first.require(
            (row["background"], row["index"], row["static"], row["drift"], row["law"]) == item[:-1]
            and first.agree(json.loads(first.compact(asdict(case))), row["case"])
            and first.agree(case.truth(), row["reference"]),
            "Unexpected condition or reference",
        )
        used = set()
        for method, run in row["outcomes"].items():
            history = []
            for step in run["steps"]:
                first.require(type(step) is int and 0 <= step < len(row["readings"]), "Invalid step")
                used.add(step)
                r = row["readings"][step]
                first.require(first.agree(case.read(r["action"], history), r), "Observation mismatch")
                history.append(r)
            first.require(tuple(r["action"] for r in history[:8]) == METHODS[method][0], "Prefix changed")
            validate_evidence(run["submission"], history)
        first.require(len(used) == len(row["readings"]), "Orphaned measurements")
        if rerun:
            first.require(first.agree(evaluate(item), row), f"Decision mismatch in row {i}")
    result = analyze(first.load_rows(out), n, plan["phase"])
    first.require(
        first.agree(result, json.loads((out / "results.json").read_bytes())), "Published metrics mismatch"
    )
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--verify", type=Path)
    mode.add_argument("--final", type=Path)
    mode.add_argument("--develop", type=Path)
    parser.add_argument("--rerun", action="store_true")
    args = parser.parse_args()
    if args.rerun and not args.verify:
        parser.error("--rerun requires --verify")
    if args.final:
        if subprocess.check_output(["git", "status", "--porcelain", "--", *SOURCES], cwd=ROOT):
            parser.error("Commit all study inputs before generating final cases")
        report = write_run(args.final, secrets.randbits(63), N, "final")
    elif args.develop:
        report = write_run(args.develop, 77214, 1, "development")
    else:
        report = verify(args.verify, args.rerun)
    print(first.compact({k: report[k] for k in ("apparatuses", "variants", "runs", "primary")}))
