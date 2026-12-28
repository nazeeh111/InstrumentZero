#!/usr/bin/env python3
"""Rehearse a fixed sequence of local development probes and a separate lost-reply drill."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile

from instrumentzero import arena
from instrumentzero.arena.client import Client, policy
from instrumentzero.arena.queue import Broker
from instrumentzero.arena.service import audit, start_simulation, verify_receipt
from instrumentzero.arena.transport import local
from instrumentzero.publication import publish

# This sequence is fixed before the first server launch. The last ordinary
# slot repeats the first after three intervening admissions and a fresh reset.
PROBES = (("contrast", 42), ("fixed", 42), ("fixed", 0), ("contrast", 0), ("contrast", 42))


class _DroppedReply(OSError):
    """Intentional client-boundary failure after a real service call."""


def _save(path, obj):
    publish(path, (json.dumps(obj, allow_nan=False, indent=2) + "\n").encode())


def _check(ok):
    if not ok:
        raise ValueError("Probe contract failed.")


def _stamp():
    return datetime.now(timezone.utc).isoformat()


def _probe(store, spec, seen, controls):
    """One attempt only. An uncertain job is never cleared to make later probes pass."""
    name, seed = spec["policy"], spec["seed"]
    row = dict(
        **spec,
        started_utc=_stamp(),
        success=False,
        calls=0,
        exchange_errors=0,
        policy_errors=0,
        dropped_replies=0,
    )
    started, cpu, usage = time.perf_counter(), time.process_time(), os.times()
    stage = "admission"
    try:
        broker = Broker(store)
        ticket = start_simulation(broker, phase="development", seed=seed)
        sid = ticket["session"]
        _check(sid not in seen)
        seen.add(sid)

        def decide(records, choices):
            try:
                return policy(name)(records, choices)
            except Exception:
                row["policy_errors"] += 1
                raise

        def connect(send, *, drop=False):
            def counted(auth, command):
                row["calls"] += 1
                try:
                    reply = send(auth, command)
                except Exception:
                    row["exchange_errors"] += 1
                    raise
                if drop and command.get("op") == "request":
                    row["dropped_replies"] += 1
                    raise _DroppedReply
                return reply

            return Client(ticket, transport=counted)

        stage = "startup"
        with local(store) as send:
            client = connect(send, drop=spec["drill"])
            stage = "initial_status"
            initial = client.status()
            _check(initial["phase"] == "development" and initial["source_kind"] == "simulation")
            _check(initial["status"] == "active" and not initial["attempts"] and not initial["records"])
            _check(not initial["spent_s"] and initial["pending"] is None and initial["result"] is None)
            row["cold_status_wall_s"] = time.perf_counter() - started
            if spec["drill"]:
                # Deliberately discard a real reply in the client. Close the
                # child and use a new one before consulting durable state.
                stage = "drop_reply"
                try:
                    client.request("zero", "lost")
                except _DroppedReply:
                    pass
                else:
                    raise ValueError("Failure injection did not run.")
            else:
                stage = "policy"
                state = client.play(decide)

        if spec["drill"]:
            stage = "reconnect"
            with local(store) as send:
                client = connect(send)
                prior = client.lookup("lost")
                _check(prior["job"]["status"] == "completed" and prior["attempts"] == 1)
                _check(len(prior["records"]) == 1 and prior["records"][0]["action"] == "zero")
                _check(prior["spent_s"] == prior["job"]["cost_s"])
                # Deliberately challenge idempotency only after observing completion.
                _check(client.request("zero", "lost") == prior)
                state = client.play(decide)

        stage = "receipt"
        receipt = audit(broker, sid)
        check = verify_receipt(receipt)
        trial = receipt["trial"]
        _check(state["status"] == "finished" and state["result"] == trial["result"])
        _check(state["records"] == trial["records"] and state["submission"] == trial["submission"])
        _check(broker.current() is None and check["verified"])
        previous = controls.get("last_release")
        _check(previous is None or receipt["reset"]["at"] > previous)
        controls["last_release"] = receipt["events"][-1]["at"]
        if spec["drill"]:
            _check(sum(job["key"] == "lost" for job in receipt["jobs"]) == 1)
        stage = "reset_replay"
        control = (name, seed)
        values = (trial["records"], trial["submission"], trial["result"], trial["spent_s"])
        if spec["repeat"]:
            _check(controls.get(control) == values)
        else:
            controls[control] = values
        row.update(
            success=True,
            verified_reset=True,
            verified_receipt=True,
            diagnosis=check["diagnosis"],
            correct=check["correct"],
            score=check["score"],
            simulated_cost_s=check["spent_s"],
            actions=[r["action"] for r in trial["records"]],
            calibration=receipt["calibration"]["version"],
        )
    except Exception as exc:
        # A failure must stay in the denominator. Never print the exception
        # message or traceback, which could contain a private path or ticket.
        row.update(failure_stage=stage, error_type=type(exc).__name__)
    finally:
        after = os.times()
        row["client_cpu_s"] = time.process_time() - cpu
        row["children_cpu_s"] = (
            None
            if os.name == "nt"
            else (after.children_user - usage.children_user) + (after.children_system - usage.children_system)
        )
        row["wall_s"] = time.perf_counter() - started
        row["database_bytes"] = store.stat().st_size if store.exists() else 0
    return row


def _summary(rows):
    successful = sum(row["success"] for row in rows)
    return dict(
        scheduled=len(rows),
        successful=successful,
        failed=len(rows) - successful,
        success_fraction=successful / len(rows),
        failures_by_stage=dict(Counter(r["failure_stage"] for r in rows if not r["success"])),
        calls=sum(r["calls"] for r in rows),
        exchange_errors=sum(r["exchange_errors"] for r in rows),
        policy_errors=sum(r["policy_errors"] for r in rows),
        dropped_replies=sum(r["dropped_replies"] for r in rows),
        wall_s=sum(r["wall_s"] for r in rows),
        client_cpu_s=sum(r["client_cpu_s"] for r in rows),
        children_cpu_s=(None if os.name == "nt" else sum(r["children_cpu_s"] for r in rows)),
        peak_sampled_database_bytes=max(r["database_bytes"] for r in rows),
    )


def _sources():
    # Bind the measured path to its installed implementation. Omit local paths.
    root = Path(arena.__file__).parent
    names = (
        "cli",
        "client",
        "commands",
        "inference",
        "policies",
        "protocol",
        "queue",
        "scoring",
        "service",
        "simulator",
        "transport",
    )
    files = [Path(__file__), root.parent / "design.py", *(root / f"{name}.py" for name in names)]
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in files}


def rehearse(output: Path):
    output.mkdir(parents=True, exist_ok=False)
    probes = [
        dict(slot=i, policy=name, seed=seed, repeat=i == len(PROBES), drill=False)
        for i, (name, seed) in enumerate(PROBES, 1)
    ]
    drill = dict(slot=len(probes) + 1, policy="contrast", seed=42, repeat=True, drill=True)
    plan = dict(
        schema="instrumentzero.local-probes/1",
        source_kind="simulation",
        phase="development",
        declared_utc=_stamp(),
        runtime=dict(python=platform.python_version(), system=platform.system(), machine=platform.machine()),
        source_sha256=_sources(),
        independent_users=0,
        physical_measurements=0,
        transport="local child process over pipes",
        probes=probes,
        recovery=drill,
    )
    _save(output / "plan.json", plan)
    seen, controls = set(), {}
    with NamedTemporaryFile(dir=output, suffix=".sqlite", delete=False) as handle:
        store = Path(handle.name)
    try:
        ordinary = [_probe(store, spec, seen, controls) for spec in probes]
        fault = _probe(store, drill, seen, controls)
    finally:
        store.unlink(missing_ok=True)
    result = dict(
        plan=plan,
        finished_utc=_stamp(),
        admissions=len(seen),
        ordinary=_summary(ordinary),
        probes=ordinary,
        recovery=fault,
        passed=all(r["success"] for r in [*ordinary, fault]),
    )
    _save(output / "report.json", result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output", required=True, type=Path, help="New directory for plan and measured report"
    )
    args = parser.parse_args()
    try:
        report = rehearse(args.output)
    except FileExistsError:
        parser.error("Use a new directory. An existing rehearsal cannot be overwritten.")
    print(json.dumps(dict(ordinary=report["ordinary"], recovery_passed=report["recovery"]["success"])))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
