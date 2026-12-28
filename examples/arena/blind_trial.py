"""Run or replay one policy-blinded final simulation on a disposable local service.

The demonstration host is also the evaluator. A fresh trial uses a private store,
not a participant-chosen seed. Its closed JSON discloses the condition for
reproduction. Never distribute the operator database or the participant ticket.
"""

from __future__ import annotations

import argparse
import json
import math
import tempfile
from pathlib import Path
from statistics import fmean

from instrumentzero.arena.client import Client, policy
from instrumentzero.arena.queue import Broker
from instrumentzero.arena.scenarios import scenario
from instrumentzero.arena.scoring import prediction
from instrumentzero.arena.service import audit, start_simulation, verify_receipt
from instrumentzero.arena.transport import local, parse
from instrumentzero.arena.trial import run_trial
from instrumentzero.arena.verification import matches
from instrumentzero.publication import publish


def acquire():
    """The local client gets no condition, official answer or score."""
    with tempfile.TemporaryDirectory(prefix="spring-final-") as tmp:
        path = Path(tmp) / "example.sqlite"
        broker = Broker(path)
        ticket = start_simulation(broker, phase="final", kind="mixed")
        with local(path) as request:

            def participant(auth, command):
                reply = request(auth, command)
                hidden = {"context", "generator", "reference", "seed", "truth", "kind", "reset"}
                if hidden.intersection(reply) or reply.get("result") is not None:
                    raise ValueError("Private evidence reached the participant.")
                return reply

            state = Client(ticket, transport=participant).play(policy("bracket"))
            if state["status"] != "finished":
                raise ValueError("Unexpected pending work in the simulated trial.")
        return audit(broker, ticket["session"])


def replay(receipt):
    """Check the full submission and the independent simulated tangent fixture."""
    check = verify_receipt(receipt)
    trial = receipt["trial"]
    cfg = trial["generator"]
    if trial["phase"] != "final" or cfg["kind"] != "mixed":
        raise ValueError("Expected a mixed final simulation.")
    fresh = run_trial(scenario(cfg["seed"], phase="final", kind="mixed"), "bracket")
    if not (
        matches(fresh["records"], trial["records"])
        and matches(prediction(fresh["estimate"]), trial["submission"])
        and matches(fresh["result"], trial["result"])
    ):
        raise ValueError("The released readings or submission differ from a bracket replay.")
    result = trial["result"]
    gauge = result["reference"]
    zero, low, mid = (fmean(row) for row in gauge["raw_mm"])
    # The three-point forward derivative removes a common zero and quadratic term.
    reference = 400 / (-3 * zero + 4 * low - mid)
    if not math.isclose(reference, gauge["stiffness_n_m"], rel_tol=1e-12):
        raise ValueError("The raw tangent gauge disagrees with the reference.")
    estimate = trial["submission"]["stiffness_n_m"]
    differences = (
        abs(x - y)
        for saved, computed in zip(trial["records"], fresh["records"], strict=True)
        for x, y in zip(saved["raw_mm"], computed["raw_mm"], strict=True)
    )
    return {
        **check,
        "phase": trial["phase"],
        "truth": result["truth"],
        "estimate_n_m": estimate,
        "interval_n_m": trial["submission"]["interval_n_m"],
        "scoring_target_n_m": result["stiffness_n_m"],
        "simulated_tangent_fixture_n_m": reference,
        "estimate_minus_fixture_n_m": None if estimate is None else estimate - reference,
        "maximum_replay_difference_mm": max(differences, default=None),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--out", type=Path, help="New path to receive one disclosed simulation audit")
    mode.add_argument("--replay", type=Path, help="Recompute the policy and reference on a released audit")
    args = parser.parse_args()
    if args.out:
        if args.out.exists() or args.out.is_symlink() or not args.out.parent.is_dir():
            parser.error("Choose an unused file in an existing directory before starting a trial.")
        receipt = acquire()
        result = replay(receipt)
        publish(args.out, json.dumps(receipt, allow_nan=False, indent=2).encode() + b"\n")
    else:
        with args.replay.open("rb") as source:
            data = source.read(1024 * 1024 + 1)
        if len(data) > 1024 * 1024:
            parser.error("A single simulation audit should be smaller than 1 MiB.")
        result = replay(parse(data))
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
