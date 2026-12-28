"""Signed drift follow-up. Freeze independently and exclude the original draw's seeds."""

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
from dataclasses import asdict, replace
from pathlib import Path

import arena_study as original
import numpy as np
import scipy

from instrumentzero.arena import bracket
from instrumentzero.arena.inference import infer
from instrumentzero.arena.protocol import LABELS, available
from instrumentzero.arena.scoring import prediction, validate_evidence
from instrumentzero.arena.simulator import DEV, HELD, make_case

ROOT = original.ROOT
FIRST = "benchmarks/spring-v1/final/plan.json"
SOURCES = original.SOURCES + [
    FIRST,
    "scripts/bracket_study.py",
    "docs/arena/BRACKET.md",
    "src/instrumentzero/arena/bracket.py",
]
BASE = ("contrast", "fixed", "reordered", "information", "direct")
SCHEMA = "spring-bracket-study/1"


def hashes():
    return {k: hashlib.sha256((ROOT / k).read_bytes()).hexdigest() for k in SOURCES}


def variants(phase, master, count):
    if phase not in ("development", "final") or type(count) is not int or not 1 <= count <= 1000:
        raise ValueError("Invalid phase or count")
    rng = random.Random(master)
    final = phase == "final"
    first = json.loads((ROOT / FIRST).read_text())
    used = {c.seed for *_, c in original.cases("final", first["master_seed"], first["count"])}

    def fresh():
        while True:
            seed = rng.randrange(2**30) + int(final) * 2**30
            if seed not in used:
                used.add(seed)
                return seed

    for name in HELD if final else DEV:
        for i in range(count):
            yield "combinations" if final else "controls", name, i, make_case(fresh(), phase, condition=name)
    for background in ("nominal", "specimen", "mount") if final else ("nominal",):
        sensor = "+".join(k for k in LABELS if k in ("sensor", background))
        for i in range(count):
            seed = fresh()
            drift = rng.choice((-1, 1)) * rng.uniform(0.10, 0.30)
            memory = rng.choice((-1, 1)) * rng.uniform(0.09, 0.27)
            for static in (0, 1):
                base = make_case(seed, phase, condition=sensor if static else background)
                for time_on, prev_on in ((0, 0), (0, 1), (1, 0), (1, 1)):
                    changing = bool(time_on or prev_on)
                    current = replace(
                        base,
                        kind="history" if changing else "standard",
                        condition=sensor if changing else base.condition,
                        drift_mm=drift * time_on,
                        memory_mm_per_n=memory * prev_on,
                    )
                    yield f"history_{static}{time_on}{prev_on}", background, i, current


def paired(case):
    policies = BASE if case.gauges else tuple(k for k in BASE if k != "reordered")
    trial = original.evaluate(case, policies)
    records, indices = [], []
    while True:
        choices = available(records, case.gauges)
        action, _ = bracket.choose(records, choices)
        if action is None:
            break
        if action not in choices:
            raise ValueError("Unavailable bracket action.")
        record = case.read(action, records)
        indices.append(len(trial["readings"]))
        trial["readings"].append(record)
        records.append(record)
    estimate = bracket.estimate(records)
    static = infer(records)
    for name, result, bad in (
        ("bracket", estimate, estimate["residual_rejection"]),
        ("static_refit", static.estimate(), static.bad_fit),
    ):
        answer = prediction(result)
        validate_evidence(answer, records)
        trial["outcomes"][name] = dict(steps=indices, submission=answer, residual_rejection=bad)
    return trial


def summarize(rows):
    groups = defaultdict(lambda: defaultdict(list))
    blocks = defaultdict(lambda: defaultdict(list))
    units = defaultdict(lambda: defaultdict(list))
    count = 0
    for row in rows:
        block = row["block"]
        domain = (
            ("dynamic" if block.endswith(("01", "10", "11")) else "static")
            if block.startswith("history_")
            else block
        )
        scores = {name: original.metrics(row, name) for name in row["outcomes"]}
        count += len(scores)
        for name, score in scores.items():
            groups[domain][name].append(score)
            blocks[block][name].append(score)
            if domain == "dynamic":
                key = (row["stratum"], row["replicate"])
                units[name][key].append(scores["bracket"]["correct"] - score["correct"])

    def table(data):
        return {block: {k: original.summarize(v) for k, v in items.items()} for block, items in data.items()}

    comparisons = {}
    for method, pairs in units.items():
        if method == "bracket":
            continue
        # Six variants of one rig are a cluster. Resample the cluster once.
        by_background = defaultdict(list)
        for (background, _), diffs in sorted(pairs.items()):
            original.require(len(diffs) == 6, "Incomplete dynamic cluster")
            by_background[background].append(sum(diffs) / 6)
        rng = np.random.default_rng(9281)
        boot = np.zeros(10000)
        for sample in by_background.values():
            boot += rng.choice(sample, (len(boot), len(sample))).sum(axis=1)
        comparisons[method] = dict(
            apparatuses=len(pairs),
            difference=sum(sum(v) for v in by_background.values()) / len(pairs),
            interval=np.quantile(boot / len(pairs), [0.025, 0.975]).tolist(),
        )
    return dict(
        source_kind="simulation",
        policy_runs=count,
        domains=table(groups),
        blocks=table(blocks),
        bracket_minus_dynamic=comparisons,
    )


def study(out, phase, master, count):
    out.mkdir(parents=True, exist_ok=False)
    plan = dict(
        schema=SCHEMA,
        source_kind="simulation",
        master_seed=master,
        phase=phase,
        count=count,
        source_sha256=hashes(),
        revision=subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        python=platform.python_version(),
        numpy=np.__version__,
        scipy=scipy.__version__,
    )
    original.save(out / "plan.json", plan)
    with (out / "observations.jsonl.gz").open("xb") as stream:
        with gzip.GzipFile(filename="", mode="wb", fileobj=stream, mtime=0, compresslevel=6) as dest:
            for index, (block, name, i, case) in enumerate(variants(phase, master, count)):
                try:
                    row = dict(block=block, stratum=name, replicate=i, **paired(case))
                except Exception as exc:
                    original.save(
                        out / "failed.json",
                        dict(block=block, stratum=name, index=i, error=type(exc).__name__),
                    )
                    raise
                dest.write((original.compact(row) + "\n").encode())
                if (index + 1) % 100 == 0:
                    print("Recorded", index + 1, "variants", flush=True)
    result = summarize(original.load_rows(out))
    original.save(out / "results.json", result)
    original.save(
        out / "manifest.json",
        {
            f: hashlib.sha256((out / f).read_bytes()).hexdigest()
            for f in ("plan.json", "results.json", "observations.jsonl.gz")
        },
    )
    return result


def verify(out):
    manifest = json.loads((out / "manifest.json").read_text())
    for name in ("plan.json", "results.json", "observations.jsonl.gz"):
        original.require(
            hashlib.sha256((out / name).read_bytes()).hexdigest() == manifest[name], f"Changed {name}"
        )
    plan = json.loads((out / "plan.json").read_text())
    original.require(plan["schema"] == SCHEMA and plan["source_sha256"] == hashes(), "Method changed.")
    expected = variants(plan["phase"], plan["master_seed"], plan["count"])
    for row, (block, name, i, case) in zip(original.load_rows(out), expected, strict=True):
        original.require(asdict(case) == row["case"], "Condition differs")
        fresh = dict(block=block, stratum=name, replicate=i, **paired(case))
        original.require(original.agree(fresh, row), f"Replay mismatch at {block}/{name}/{i}")
    result = summarize(original.load_rows(out))
    original.require(
        original.agree(result, json.loads((out / "results.json").read_text())), "Statistics mismatch"
    )
    return result


def recover(directory, out):
    """Preserve the original draw and check previously completed rows after a numerical repair."""
    first = json.loads((directory / "plan.json").read_text())
    failed = json.loads((directory / "failed.json").read_text())
    manifest = json.loads((directory / "manifest.json").read_text())
    for name in ("plan.json", "failed.json", "observations.jsonl.gz"):
        original.require(
            hashlib.sha256((directory / name).read_bytes()).hexdigest() == manifest[name],
            "Damaged recovery input",
        )
    if first["phase"] != "final" or first["schema"] != SCHEMA:
        raise ValueError("Expected an interrupted final run.")
    prior = list(original.load_rows(directory))
    cases = variants("final", first["master_seed"], first["count"])
    for item in prior:
        block, name, i, case = next(cases)
        original.require(
            (block, name, i, asdict(case))
            == (item["block"], item["stratum"], item["replicate"], item["case"]),
            "Interrupted study condition changed",
        )
    block, name, index, case = next(cases)
    original.require(
        (block, name, index) == (failed["block"], failed["stratum"], failed["index"]),
        "Failure position differs",
    )
    paired(case)
    result = study(out, first["phase"], first["master_seed"], first["count"])
    rows = original.load_rows(out)
    for row in prior:
        original.require(row == next(rows), "Previously completed row changed")
    original.save(
        out / "recovery.json",
        dict(
            previous_revision=first["revision"],
            previous_manifest=manifest,
            verified_identical_prefix=len(prior),
            failed_position=failed,
            same_draw=True,
        ),
    )
    return result


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--develop", type=Path)
    mode.add_argument("--final", type=Path)
    mode.add_argument("--verify", type=Path)
    ap.add_argument("--recover", type=Path, help="For --final only. Preserve the existing interrupted draw.")
    args = ap.parse_args()
    if args.recover and not args.final:
        ap.error("--recover requires --final")
    if args.develop:
        result = study(args.develop, "development", 78819, 10)
    elif args.final:
        if subprocess.check_output(["git", "status", "--porcelain", "--", *SOURCES], cwd=ROOT):
            raise SystemExit("Freeze source changes first.")
        result = (
            recover(args.recover, args.final)
            if args.recover
            else study(args.final, "final", secrets.randbits(63), 100)
        )
    else:
        result = verify(args.verify)
    print(
        original.compact({"policy_runs": result["policy_runs"], "dynamic": result["bracket_minus_dynamic"]})
    )
