"""Fresh balanced drift-versus-memory evaluation of the already frozen bracket estimator."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
import platform
import random
import secrets
import subprocess
from dataclasses import asdict
from pathlib import Path

import arena_study as first
import bracket_study as followup
import numpy as np
import scipy

from instrumentzero.arena import bracket
from instrumentzero.arena.protocol import MENU, available
from instrumentzero.arena.scenarios import BACKGROUNDS, VARIANTS, factorial_case
from instrumentzero.arena.scoring import prediction, validate_evidence

ROOT = first.ROOT
SECOND = "benchmarks/spring-v1/drift/plan.json"
SOURCES = followup.SOURCES + [
    SECOND,
    "docs/arena/SPECIFICITY.md",
    "src/instrumentzero/arena/scenarios.py",
    "scripts/optical_specificity.py",
]
SCHEMA = "spring-mechanisms/1"
TARGETS = ("drift", "memory")


def hashes():
    return {p: hashlib.sha256((ROOT / p).read_bytes()).hexdigest() for p in SOURCES}


def draw(master, per_group):
    if type(per_group) is not int or not 1 <= per_group <= 1000:
        raise ValueError("Specify a positive sample count per background.")
    used = set()
    for descriptor, generate in ((followup.FIRST, first.cases), (SECOND, followup.variants)):
        plan = json.loads((ROOT / descriptor).read_text())
        used.update(c.seed for *_, c in generate("final", plan["master_seed"], plan["count"]))
    rng = random.Random(master)
    for background in BACKGROUNDS:
        for index in range(per_group):
            seed = rng.randrange(2**30, 2**31)
            while seed in used:
                seed = rng.randrange(2**30, 2**31)
            used.add(seed)
            for switches in VARIANTS:
                yield background, index, switches, factorial_case(seed, "final", background, switches)


def zero_contrasts(records):
    """Apply a two-sided, known-noise contrast to the first three unloaded checks."""
    zero = [r for r in records if r["action"] == "zero"][:3]
    first.require([r["end_s"] - r["cost_s"] for r in zero] == [0, 11, 49], "Unexpected timing")
    a, b, c = [r["value_mm"] for r in zero]
    r = 11 / 49
    sigma = MENU["zero"].sigma_mm
    drift = (c - a) * 60 / 49
    memory = (b - a - r * (c - a)) / 0.8
    return dict(
        drift=drift,
        memory=memory,
        drift_present=abs(drift) > 1.96 * math.sqrt(2) * sigma * 60 / 49,
        memory_present=abs(memory) > 1.96 * sigma * math.sqrt(1 + (1 - r) ** 2 + r**2) / 0.8,
    )


def measure(case):
    records = []
    while True:
        choices = available(records, case.gauges)
        action, _ = bracket.choose(records, choices)
        if action is None:
            break
        first.require(action in choices, "Invalid request")
        records.append(case.read(action, records))
    result = bracket.estimate(records)
    answer = prediction(result)
    validate_evidence(answer, records)
    return dict(
        records=records,
        answer=answer,
        probability={k: result[k + "_probability"] for k in TARGETS},
        control=zero_contrasts(records),
        residual_rejection=result["residual_rejection"],
    )


def generate(master, n):
    for background, index, effects, case in draw(master, n):
        prediction_record = measure(case)
        yield dict(
            background=background,
            index=index,
            switches=list(effects),
            hidden=asdict(case),
            reference=case.truth(),
            **prediction_record,
        )


def comparison(values):
    """Identically shaped strata contain complete groups of eight optical variants."""
    n = len(values)
    per = n // (len(BACKGROUNDS) * len(VARIANTS))
    x = np.asarray(values, dtype=float).reshape(len(BACKGROUNDS), per, len(VARIANTS))
    rng = np.random.default_rng(7835)
    boot = np.zeros(10000)
    for block in x.mean(axis=2):
        boot += rng.choice(block, (len(boot), per)).mean(axis=1) / len(BACKGROUNDS)
    return dict(value=float(x.mean()), interval=np.quantile(boot, [0.025, 0.975]).tolist())


def analyze(rows):
    flags, post, control, order, scores, charges = [], [], [], [], [], []
    for row in rows:
        order.append((row["background"], row["index"], tuple(row["switches"])))
        flags.append(row["switches"][1:])
        post.append([row["probability"][k] for k in TARGETS])
        control.append([row["control"][k + "_present"] for k in TARGETS])
        scores.append(row["answer"]["diagnosis"] == row["reference"]["truth"])
        charges.append(sum(r["cost_s"] for r in row["records"]))
    n = len(order) // (len(BACKGROUNDS) * len(VARIANTS))
    first.require(
        n > 0 and order == [(b, i, v) for b in BACKGROUNDS for i in range(n) for v in VARIANTS],
        "Incomplete or shuffled blocks",
    )
    truth = np.asarray(flags, dtype=bool)
    p = np.asarray(post)
    first.require(np.isfinite(p).all() and np.all((p >= 0) & (p <= 1)), "Invalid probability")
    methods = {"bracket": p >= 0.5, "zero_contrasts": np.asarray(control, dtype=bool)}
    tables = {}
    for method, decisions in methods.items():
        correct = decisions == truth
        stats = dict(
            joint_correct=int(correct.all(axis=1).sum()), joint_accuracy=comparison(correct.all(axis=1))
        )
        for j, key in enumerate(TARGETS):
            hit, miss = truth[:, j] & decisions[:, j], truth[:, j] & ~decisions[:, j]
            false, negative = ~truth[:, j] & decisions[:, j], ~truth[:, j] & ~decisions[:, j]
            stats[key] = dict(
                tp=int(hit.sum()),
                fn=int(miss.sum()),
                fp=int(false.sum()),
                tn=int(negative.sum()),
                sensitivity=float(hit.sum() / truth[:, j].sum()),
                specificity=float(negative.sum() / (~truth[:, j]).sum()),
                balanced_accuracy=comparison(correct[:, j]),
            )
            if method == "bracket":
                stats[key]["brier"] = float(np.mean((p[:, j] - truth[:, j]) ** 2))
        tables[method] = stats
    delta = (methods["bracket"] == truth).astype(float) - (methods["zero_contrasts"] == truth)
    return dict(
        source_kind="simulation",
        n=len(order),
        independent_apparatuses=len(order) // 8,
        methods=tables,
        bracket_minus_control={key: comparison(delta[:, i]) for i, key in enumerate(TARGETS)},
        public_labels_correct=sum(scores),
        mean_simulated_seconds=sum(charges) / len(charges),
    )


def study(out, master, n):
    out.mkdir(parents=True, exist_ok=False)
    plan = dict(
        schema=SCHEMA,
        source_kind="simulation",
        master_seed=master,
        per_background=n,
        revision=subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        python=platform.python_version(),
        numpy=np.__version__,
        scipy=scipy.__version__,
        source_sha256=hashes(),
    )
    first.save(out / "plan.json", plan)
    with (out / "observations.jsonl.gz").open("xb") as raw:
        with gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as data:
            for i, row in enumerate(generate(master, n)):
                data.write((first.compact(row) + "\n").encode())
                if (i + 1) % 400 == 0:
                    print(f"Recorded {i + 1} variants", flush=True)
    report = analyze(first.load_rows(out))
    first.save(out / "results.json", report)
    first.save(
        out / "manifest.json",
        {
            f: hashlib.sha256((out / f).read_bytes()).hexdigest()
            for f in ("plan.json", "results.json", "observations.jsonl.gz")
        },
    )
    return report


def verify(out):
    manifest = json.loads((out / "manifest.json").read_text())
    for name in ("plan.json", "results.json", "observations.jsonl.gz"):
        first.require(
            hashlib.sha256((out / name).read_bytes()).hexdigest() == manifest[name], "Changed " + name
        )
    plan = json.loads((out / "plan.json").read_text())
    first.require(plan["schema"] == SCHEMA and plan["source_sha256"] == hashes(), "Method changed.")
    expected = generate(plan["master_seed"], plan["per_background"])
    for i, (a, b) in enumerate(zip(expected, first.load_rows(out), strict=True)):
        first.require(first.agree(a, b), f"Record mismatch at index {i}")
    actual = analyze(first.load_rows(out))
    first.require(first.agree(actual, json.loads((out / "results.json").read_text())), "Score mismatch")
    return actual


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--verify", type=Path)
    mode.add_argument("--final", type=Path)
    args = ap.parse_args()
    if args.final:
        if subprocess.check_output(["git", "status", "--porcelain", "--", *SOURCES], cwd=ROOT):
            raise SystemExit("Freeze method sources before the final draw.")
        result = study(args.final, secrets.randbits(63), 50)
    else:
        result = verify(args.verify)
    print(first.compact(result))
