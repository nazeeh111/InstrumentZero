"""One rig, one participant ticket and a strict separation of private and public fields."""

from __future__ import annotations

import hashlib
import json
import math
import random
import re
import secrets

from .conditions import generate
from .protocol import BUDGET, MENU, available, check_seed, menu
from .queue import Broker, _check_reset, _json, _matches, _number, _tag, _valid
from .scoring import score, validate_evidence
from .simulator import VERSION

OPERATIONS = {
    "status": set(),
    "request": {"key", "action"},
    "lookup": {"key"},
    "cancel": {"key"},
    "finish": {"submission"},
}
PUBLIC_RECORD = (
    "action",
    "force_n",
    "cost_s",
    "end_s",
    "value_mm",
    "sigma_mm",
    "raw_mm",
    "calibration_version",
)
PUBLIC_JOB = ("action", "cost_s", "key", "status")


def owner_id(token):
    if not isinstance(token, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{43}", token):
        raise ValueError("Invalid participant ticket.")
    return hashlib.sha256(token.encode()).hexdigest()


def _select(row, keys):
    return {k: row[k] for k in keys} if row else None


def new_ticket(broker, phase, context, calibration, reset, gauges):
    token = secrets.token_urlsafe(32)
    costs = {a: MENU[a].cost_s for a in available([], gauges)}
    sid = broker.start(owner_id(token), phase, context, calibration, reset, costs, BUDGET)
    return {"session": sid, "token": token}


def start_simulation(broker: Broker, *, phase="development", seed=None, kind="standard"):
    if phase == "final" and seed is not None:
        raise ValueError("Final sessions draw a fresh seed on the server.")
    if seed is None:
        seed = secrets.randbelow(2**31)
    case = generate(check_seed(seed), phase, kind)
    now = broker.clock()
    # A distinct baseline fixture precedes each blinded change. This verifies
    # the software's reset rules, not a physical return to zero.
    rng = random.Random(secrets.randbits(64))
    reset = dict(
        at=now,
        zero_mm=rng.uniform(-0.01, 0.01),
        span_mm=rng.uniform(9.99, 10.01),
        return_mm=rng.uniform(-0.01, 0.01),
    )
    cal = dict(version=VERSION, valid_from=now - 1, expires=now + 3600)
    context = dict(mode="simulated", seed=seed, kind=kind)
    return new_ticket(broker, phase, context, cal, reset, case.gauges)


def _case(trial):
    context = trial["context"]
    return generate(context["seed"], trial["phase"], context["kind"])


def _reference(trial):
    if trial["context"]["mode"] == "simulated":
        return _case(trial).truth()
    return trial["context"]["reference"]


def _public(trial, job=None):
    simulated = trial["context"]["mode"] == "simulated"
    pending = trial["pending"]
    choices = []
    if trial["status"] == "active" and not pending and trial["attempts"] < 64:
        choices = available(trial["records"], "mount" in trial["costs"], trial["spent_s"])
        if trial.get("revision_charged"):
            choices = [a for a in choices if a != "revise"]
    # Development gets immediate feedback. A supervisor releases final results
    # offline only after the slate is closed. Never expose a raw trial dict.
    result = None
    if simulated and trial["phase"] == "development" and trial["status"] == "finished":
        result = score(trial["submission"], _reference(trial))
    return dict(
        session=trial["id"],
        phase=trial["phase"],
        status=trial["status"],
        attempts=trial["attempts"],
        source_kind="simulation" if simulated else "supervised input",
        budget_s=trial["budget_s"],
        spent_s=trial["spent_s"],
        remaining_s=trial["budget_s"] - trial["spent_s"],
        actions=menu(choices),
        records=[
            {
                **_select(r, PUBLIC_RECORD),
                **({"measured_force_n": r["measured_force_n"]} if "measured_force_n" in r else {}),
            }
            for r in trial["records"]
        ],
        pending=_select(pending, PUBLIC_JOB),
        job=_select(job, PUBLIC_JOB),
        submission=trial["submission"],
        result=result,
    )


def _simulate(broker, sid, owner, job):
    """A claim commits before any execution. A second claimant can only observe."""
    key = job["key"]
    if job["status"] != "queued":
        return job
    try:
        broker.claim(sid, key, VERSION)
    except ValueError:
        current = broker.get(sid, owner, key)
        if current["status"] != "queued":
            return current
        raise
    try:
        trial = broker.session(sid, owner)
        record = _case(trial).read(job["action"], trial["records"], trial["spent_s"] - job["cost_s"])
        return broker.complete(sid, key, VERSION, record)
    except Exception:
        broker.uncertain(sid, key, "Simulation interrupted after claim")
        raise


def dispatch(broker, ticket, command):
    """The entire participant surface. Supervisor operations have no network route."""
    if not isinstance(ticket, dict) or set(ticket) != {"session", "token"}:
        raise ValueError("Invalid ticket.")
    sid, owner = ticket["session"], owner_id(ticket["token"])
    if not isinstance(command, dict):
        raise ValueError("Expected a JSON command.")
    op = command.get("op")
    if not isinstance(op, str) or op not in OPERATIONS or set(command) != OPERATIONS[op] | {"op"}:
        raise ValueError("Unsupported command or fields.")
    job = None
    if "key" in command:
        key = command["key"]
        if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", key):
            raise ValueError("Expected a bounded request key.")
        if op == "request":
            job = broker.submit(sid, owner, key, command["action"])
            if broker.session(sid, owner)["context"]["mode"] == "simulated":
                job = _simulate(broker, sid, owner, job)
        elif op == "lookup":
            job = broker.get(sid, owner, key)
        elif op == "cancel":
            job = broker.cancel(sid, owner, key)
    if op == "finish":
        validate_evidence(command["submission"], broker.session(sid, owner)["records"])
        broker.finish(sid, owner, command["submission"])
    return _public(broker.session(sid, owner), job)


def _audit_trial(trial):
    receipt = _public(trial)
    if trial["status"] == "finished" and receipt["result"] is None:
        receipt["result"] = score(trial["submission"], _reference(trial))
    if trial["context"]["mode"] == "simulated":
        receipt["generator"] = dict(
            seed=trial["context"]["seed"], kind=trial["context"]["kind"], version=VERSION
        )
    return receipt


def audit(broker, sid):
    """Supervisor-only export. No credentials or owner digest are exported."""
    # A closed trial is immutable. Fetch it before collecting the journal.
    trial = broker.closed(sid)
    schema = (
        "instrumentzero.aborted-trial/1"
        if trial["status"] == "aborted"
        else "instrumentzero.diagnostic-trial/1"
    )
    return dict(
        **(
            {"supervised_setup": trial["context"]["setup"]}
            if trial["context"]["mode"] == "supervised"
            else {}
        ),
        schema=schema,
        trial=_audit_trial(trial),
        calibration=trial["calibration"],
        reset=trial["reset"],
        jobs=broker.jobs(sid),
        events=broker.events(sid),
        elapsed_s=trial["ended_at"] - trial["started_at"],
    )


def _same(left, right):
    """Compare JSON including booleans, which otherwise compare equal to 0 and 1."""
    return json.dumps(left, sort_keys=True, allow_nan=False) == json.dumps(
        right, sort_keys=True, allow_nan=False
    )


def _close_sample(actual, predicted, tolerance):
    if isinstance(predicted, list):
        return (
            isinstance(actual, list)
            and len(actual) == len(predicted)
            and all(_close_sample(x, y, tolerance) for x, y in zip(actual, predicted, strict=True))
        )
    if predicted is None:
        return actual is None
    return type(actual) is float and math.isclose(actual, predicted, rel_tol=0, abs_tol=tolerance)


def _same_readout(actual, predicted, *, fixture=False):
    """Allow libm roundoff only in independently regenerated Gaussian readings."""
    if not isinstance(actual, dict) or actual.keys() != predicted.keys():
        return False
    limits = {"raw_mm": 1e-12, "stiffness_n_m" if fixture else "value_mm": 1e-10 if fixture else 1e-12}
    return all(
        _close_sample(actual[key], value, limits[key]) if key in limits else _same(actual[key], value)
        for key, value in predicted.items()
    )


def _check_job(job, rows, cal):
    """One queue reservation, then cancellation or a claim and its disposition."""
    first, last = rows[0], rows[-1]
    if (
        first["event"] != "queued"
        or not _same(first["detail"], dict(action=job["action"], cost_s=job["cost_s"]))
        or last["event"] != job["status"]
    ):
        raise ValueError("Mismatched request or disposition.")
    expected = dict(
        sid=first["sid"],
        key=first["key"],
        action=job["action"],
        cost_s=job["cost_s"],
        status=last["event"],
        queued_at=first["at"],
        started_at=None,
        ended_at=last["at"],
        version=None,
        observed_version=None,
        record=None,
    )
    index = 1
    while index < len(rows) and rows[index]["event"] == "claim_rejected":
        index += 1
    if last["event"] == "cancelled":
        if index != len(rows) - 1 or last["detail"] != {"reason": "Participant cancellation"}:
            raise ValueError("Invalid pre-execution cancellation.")
    else:
        if index >= len(rows) - 1 or rows[index]["event"] != "running":
            raise ValueError("Missing execution claim.")
        expected.update(started_at=rows[index]["at"], version=VERSION)
        _check_disposition(expected, rows[index:], cal, job["record"])
    if not _same(job, expected):
        raise ValueError("Job differs from its event history.")


def _check_disposition(job, rows, cal, record):
    """A disputed reading can arrive once, before adjudication or on recovery."""
    claim, last = rows[0], rows[-1]
    if claim["detail"] != {"version": VERSION} or not _valid(cal, VERSION, claim["at"]):
        raise ValueError("Invalid execution claim.")
    status, detail = last["event"], last["detail"]
    if len(rows) == 2:
        if status != "completed" or not _same(detail, dict(version=VERSION, matched=True)):
            raise ValueError("Expected a matched completion after the claim.")
    else:
        disputed = rows[1:-1]
        if len(disputed) > 2 or any(r["event"] != "uncertain" for r in disputed):
            raise ValueError("Invalid dispute history.")
        if set(disputed[0]["detail"]) == {"reason"}:
            _tag(disputed[0]["detail"]["reason"])
            disputed = disputed[1:]
        if disputed:
            # Only an invalid receipt can itself initiate a dispute. A valid
            # receipt after a stop remains quarantined until reconciliation.
            capture = disputed[0]
            if len(disputed) != 1 or set(capture["detail"]) != {"version", "matched"}:
                raise ValueError("Invalid quarantined receipt.")
            version = _tag(capture["detail"]["version"])
            _json(record)
            matched = capture["at"] >= rows[-3]["at"] and _matches(
                {"calibration": cal}, job, version, record, capture["at"]
            )
            if (
                capture["detail"]["matched"] is not matched
                or (matched and len(rows) == 3)
                or (not matched and status == "completed")
                or status == "not_executed"
            ):
                raise ValueError("Disposition contradicts the quarantined receipt.")
            job.update(ended_at=capture["at"], observed_version=version, record=record)
        evidence = _tag(detail.get("evidence"))
        if detail != dict(evidence=evidence, version=VERSION if status == "completed" else None):
            raise ValueError("Invalid adjudication evidence or version.")
    if status == "completed":
        _json(record)
        if not _matches({"calibration": cal}, job, VERSION, record, last["at"]):
            raise ValueError("Invalid measurement time or version.")
        job.update(observed_version=VERSION, record=record)


def _check_events(receipt):
    """Replay ordered events, including stops and late receipts during clock faults."""
    trial, jobs, events = receipt["trial"], receipt["jobs"], receipt["events"]
    cal, reset = receipt["calibration"], receipt["reset"]
    if not isinstance(jobs, list) or not isinstance(events, list) or len(events) < 2 or len(jobs) > 64:
        raise ValueError("Missing session events or invalid job list.")
    first, last = events[0], events[-1]
    if (
        first["event"] != "started"
        or last["event"] != "finished"
        or first["key"] is not None
        or last["key"] is not None
        or last["detail"] != {"reason": None}
        or not _same(first["detail"], dict(version=VERSION, phase=trial["phase"], reset=reset))
        or set(reset) != {"at", "zero_mm", "span_mm", "return_mm"}
        or set(cal) != {"version", "valid_from", "expires"}
        or not _number(cal["valid_from"]) <= _number(first["at"]) < _number(cal["expires"])
        or _number(last["at"]) - first["at"] != _number(receipt["elapsed_s"])
    ):
        raise ValueError("Invalid session boundaries or calibration.")
    _check_reset(reset, cal, first["at"], None)
    latest, start, index = first["at"], 1, 0
    for i, row in enumerate(events):
        if (
            set(row) != {"sid", "id", "key", "event", "detail", "at"}
            or row["sid"] != trial["session"]
            or type(row["id"]) is not int
            or row["id"] <= 0
            or row["id"] != first["id"] + i
            or not isinstance(row["detail"], dict)
        ):
            raise ValueError("Discontinuous or malformed event journal.")
        name, now = row["event"], _number(row["at"])
        if now < latest and name not in ("claim_rejected", "cancelled", "uncertain"):
            raise ValueError("Execution or release during a clock regression.")
        if name == "claim_rejected":
            version = _tag(row["detail"].get("version"))
            if row["detail"] != {"version": version} or (now >= latest and _valid(cal, version, now)):
                raise ValueError("Invalid rejected claim.")
        latest = max(latest, now)
        if not 0 < i < len(events) - 1:
            continue
        if index >= len(jobs) or jobs[index]["key"] != _tag(row["key"]):
            raise ValueError("Events do not follow request order.")
        if name in ("cancelled", "completed", "discarded", "not_executed"):
            _check_job(jobs[index], events[start : i + 1], cal)
            index += 1
            start = i + 1
    if index != len(jobs):
        raise ValueError("Unfinished job in closed trial.")


def verify_receipt(receipt):
    """Recompute the public ledger, controls, sensor draws and score from a simulation receipt."""
    try:
        return _verify_receipt(receipt)
    except (KeyError, TypeError, IndexError, AttributeError) as exc:
        raise ValueError("Malformed trial receipt.") from exc


def _verify_receipt(receipt):
    if receipt.get("schema") == "instrumentzero.aborted-trial/1":
        raise ValueError("Aborted trials have no submission or score to verify.")
    if receipt.get("schema") != "instrumentzero.diagnostic-trial/1":
        raise ValueError("Unsupported trial record.")
    trial = receipt["trial"]
    if trial["status"] != "finished" or trial["source_kind"] != "simulation":
        raise ValueError("Only completed simulation receipts have reproducible sensor draws.")
    if set(receipt) != {
        "schema",
        "trial",
        "calibration",
        "reset",
        "jobs",
        "events",
        "elapsed_s",
    }:
        raise ValueError("Unexpected simulation audit fields.")
    cfg = trial["generator"]
    if cfg["version"] != VERSION or receipt["calibration"]["version"] != VERSION:
        raise ValueError("Unknown calibration or simulation version.")
    _check_events(receipt)
    case = generate(cfg["seed"], trial["phase"], cfg["kind"])
    records, spent, seen = [], 0, set()
    revised = False
    for job in receipt["jobs"]:
        if job["key"] in seen:
            raise ValueError("Repeated request key.")
        seen.add(job["key"])
        action = job["action"]
        if (
            action not in available(records, case.gauges, spent)
            or (revised and action == "revise")
            or type(job["cost_s"]) is not int
            or job["cost_s"] != MENU[action].cost_s
        ):
            raise ValueError("Invalid menu or charge.")
        if job["status"] in ("cancelled", "not_executed"):
            continue
        if job["status"] == "completed":
            record = case.read(action, records, spent)
            if not _same_readout(job["record"], record):
                raise ValueError("Observed readings or calibration differ from the simulation.")
            # The two saved copies must agree exactly, even on another host.
            records.append(job["record"])
        revised |= action == "revise"
        spent += job["cost_s"]
    validate_evidence(trial["submission"], records)
    expected = _audit_trial(
        dict(
            id=_tag(trial["session"]),
            phase=trial["phase"],
            status="finished",
            attempts=len(seen),
            context=dict(mode="simulated", seed=cfg["seed"], kind=cfg["kind"]),
            budget_s=BUDGET,
            spent_s=spent,
            pending=None,
            records=records,
            submission=trial["submission"],
        )
    )
    fixture = trial["result"]["reference"]
    if not _same_readout(fixture, expected["result"]["reference"], fixture=True):
        raise ValueError("The independent simulated fixture does not reproduce.")
    expected["result"]["reference"] = fixture
    if not _same(trial, expected):
        raise ValueError("Closed trial fields, measurements, cost or result do not match the receipt.")
    result = expected["result"]
    return dict(
        source_kind="simulation",
        verified=True,
        spent_s=spent,
        score=result["score"],
        diagnosis=trial["submission"]["diagnosis"],
        correct=result["correct"],
    )
