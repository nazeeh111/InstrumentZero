"""Offline paired comparison on an operator's prelisted final simulations."""

from __future__ import annotations

import hashlib
import json
import math
import re
from pathlib import Path
from statistics import fmean

from ..publication import publish
from . import conditions, scoring, service, trial
from .commands import _Once
from .protocol import BUDGET
from .transport import parse

MAX_SESSIONS = 512
MAX_AUDIT = 128 * 1024
MAX_ROSTER = 32 * 1024
MAX_REPORT = 512 * 1024
_NORMAL_EVENTS = {"started", "queued", "running", "completed", "cancelled", "finished"}


def add_parser(actions):
    parser = actions.add_parser("grade", help="Operator only. Compare closed final simulations offline.")
    parser.add_argument("--roster", action=_Once, type=Path, required=True, help="JSON array of session IDs")
    parser.add_argument("audits", type=Path, nargs="+", metavar="AUDIT.json")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--out", action=_Once, type=Path, help="Save the report at a new path")
    mode.add_argument("--check", action=_Once, type=Path, help="Recompute and check an existing report")


def _read(path, limit):
    if not path.is_file():
        raise ValueError("Expected an existing regular file.")
    with path.open("rb") as f:
        raw = f.read(limit + 1)
    if not raw or len(raw) > limit:
        raise ValueError("Empty or oversized grading input.")
    return raw


def _roster(path):
    # The shared strict decoder takes an object. Enclose the array and disallow
    # any sibling fields, including attempts to escape the wrapper.
    obj = parse(b'{"sessions":' + _read(path, MAX_ROSTER) + b"}")
    ids = obj["sessions"]
    if (
        set(obj) != {"sessions"}
        or not isinstance(ids, list)
        or not 1 <= len(ids) <= MAX_SESSIONS
        or any(not isinstance(s, str) or not re.fullmatch(r"[A-Za-z0-9_-]{32}", s) for s in ids)
        or len(set(ids)) != len(ids)
    ):
        raise ValueError(f"Roster must list 1 to {MAX_SESSIONS} distinct session IDs from arena start.")
    return ids


def _verified(roster, paths):
    if len(paths) != len(roster):
        raise ValueError("Supply one audit per roster entry. Retain missing and aborted trials as attrition.")
    entries, seeds = {}, set()
    for path in paths:
        raw = _read(path, MAX_AUDIT)
        receipt = parse(raw)
        service.verify_receipt(receipt)
        t = receipt["trial"]
        sid, cfg = t["session"], t["generator"]
        if t["phase"] != "final":
            raise ValueError("Only final simulations can be graded.")
        if any(e["event"] not in _NORMAL_EVENTS for e in receipt["events"]):
            raise ValueError("Keep incident audits private and record attrition separately.")
        if sid not in roster or sid in entries:
            raise ValueError("Unlisted or duplicate session. Keep the original roster.")
        if cfg["seed"] in seeds:
            raise ValueError("Repeated apparatus seed, including across simulation kinds.")
        seeds.add(cfg["seed"])
        entries[sid] = cfg, t["submission"], t["spent_s"], hashlib.sha256(raw).hexdigest()
    return entries


def _ratio(count, total):
    return count / total if total else None


def _summary(rows):
    n = len(rows)
    correct = sum(r["correct"] for r in rows)
    abstained = sum(r["abstained"] for r in rows)
    confident = sum(r["confident"] for r in rows)
    wrong = sum(r["false_confident"] for r in rows)
    eligible = sum(r["truth"] != "unresolved" for r in rows)
    errors = [r["relative_error"] for r in rows if r["relative_error"] is not None]
    covered = sum(r["interval_covered"] is True for r in rows)
    return dict(
        correct=correct,
        accuracy=_ratio(correct, n),
        abstentions=abstained,
        abstention_rate=_ratio(abstained, n),
        confident=confident,
        false_confident=wrong,
        false_confident_rate=_ratio(wrong, n),
        error_if_confident=_ratio(wrong, confident),
        eligible=eligible,
        estimates=len(errors),
        estimate_yield=_ratio(len(errors), eligible),
        covered=covered,
        covered_per_eligible=_ratio(covered, eligible),
        coverage=_ratio(covered, len(errors)),
        relative_rmse=round(math.sqrt(fmean(x * x for x in errors)), 12) if errors else None,
        mean_seconds=_ratio(sum(r["spent_s"] for r in rows), n),
        mean_utility=round(fmean(r["score"] for r in rows), 9) if n else None,
    )


def _paired(pairs):
    wins = sum(a["correct"] and not b["correct"] for a, b in pairs)
    losses = sum(b["correct"] and not a["correct"] for a, b in pairs)
    return dict(
        participant_only_correct=wins,
        procedure_only_correct=losses,
        ties=len(pairs) - wins - losses,
        accuracy_difference=_ratio(wins - losses, len(pairs)),
        mean_seconds_difference=_ratio(sum(a["spent_s"] - b["spent_s"] for a, b in pairs), len(pairs)),
        mean_utility_difference=round(fmean(a["score"] - b["score"] for a, b in pairs), 9) if pairs else None,
    )


def _stratum(cases):
    return dict(
        n=len(cases),
        policies={p: _summary([c[p] for c in cases]) for p in ("participant", *trial.ALL_POLICIES)},
        participant_minus_procedure={
            p: _paired([(c["participant"], c[p]) for c in cases]) for p in trial.ALL_POLICIES
        },
    )


def _outcome(answer, result, seconds):
    return dict(
        **result,
        abstained=answer["diagnosis"] == "unresolved",
        confident=answer["confidence"] >= 0.90,
        spent_s=seconds,
    )


def _grade(roster, paths):
    # Validate the entire block before spending time on any comparison.
    entries = _verified(roster, paths)
    sessions = []
    groups = {"all": [], "ordinary": [], "unresolved": []}
    for sid in roster:
        cfg, answer, seconds, digest = entries[sid]
        case = conditions.generate(cfg["seed"], "final", cfg["kind"])
        result = scoring.score(answer, case.truth())
        row = {"participant": _outcome(answer, result, seconds)}
        for name in trial.ALL_POLICIES:
            run = trial.run_trial(case, name)
            prediction = scoring.prediction(run["estimate"])
            scoring.validate_evidence(prediction, run["records"])
            row[name] = _outcome(prediction, run["result"], run["spent_s"])
        groups["all"].append(row)
        groups["unresolved" if result["truth"] == "unresolved" else "ordinary"].append(row)
        sessions.append(dict(session=sid, audit_sha256=digest))
    return dict(
        schema="instrumentzero.arena-grade/1",
        source_kind="simulation",
        phase="final",
        budget_s=BUDGET,
        scope="Descriptive only. Small samples are unstable. Identity and case selection are unverified.",
        sessions=sessions,
        strata={name: _stratum(cases) for name, cases in groups.items()},
    )


def run(args) -> int:
    if args.out and (args.out.exists() or args.out.is_symlink() or not args.out.parent.is_dir()):
        raise ValueError("Choose a fresh report path in an existing directory.")
    expected = parse(_read(args.check, MAX_REPORT)) if args.check else None
    try:
        report = _grade(_roster(args.roster), args.audits)
    except (ArithmeticError, RecursionError) as exc:
        raise ValueError("Invalid numeric or nested grading input.") from exc
    if expected is not None:
        # Normal Python equality treats True as 1. Preserve JSON types.
        if json.dumps(report, sort_keys=True, allow_nan=False) != json.dumps(expected, sort_keys=True):
            raise ValueError("Report does not match the roster and replayed audits.")
        print(json.dumps(dict(verified=True, sessions=len(report["sessions"]))))
    else:
        encoded = json.dumps(report, indent=2, allow_nan=False)
        if args.out:
            publish(args.out, (encoded + "\n").encode())
            print(f"Saved paired simulation report to {args.out}")
        else:
            print(encoded)
    return 0
