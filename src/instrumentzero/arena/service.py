"""One rig, one participant ticket and a strict separation of private and public fields."""

from __future__ import annotations

import hashlib
import random
import re
import secrets

from .protocol import BUDGET, MENU, available, check_seed, menu
from .queue import Broker, _check_reset, _valid
from .scenarios import scenario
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
    case = scenario(check_seed(seed), phase, kind)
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
    return scenario(context["seed"], trial["phase"], context["kind"])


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


def audit(broker, sid):
    """Supervisor-only export. No credentials or owner digest are exported."""
    # A closed trial is immutable. Fetch it before collecting the journal.
    trial = broker.closed(sid)
    jobs, events = broker.jobs(sid), broker.events(sid)
    receipt = _public(trial)
    receipt["result"] = score(trial["submission"], _reference(trial))
    if trial["context"]["mode"] == "simulated":
        receipt["generator"] = dict(
            seed=trial["context"]["seed"], kind=trial["context"]["kind"], version=VERSION
        )
    return dict(
        **(
            {"supervised_setup": trial["context"]["setup"]}
            if trial["context"]["mode"] == "supervised"
            else {}
        ),
        schema="instrumentzero.diagnostic-trial/1",
        trial=receipt,
        calibration=trial["calibration"],
        reset=trial["reset"],
        jobs=jobs,
        events=events,
        elapsed_s=trial["ended_at"] - trial["started_at"],
    )


def _check_events(receipt):
    """Replay the private event order against the submitted job ledger."""
    trial, jobs, events = receipt["trial"], receipt["jobs"], receipt["events"]
    cal, reset = receipt["calibration"], receipt["reset"]
    if len(events) < 2 or len(jobs) != trial["attempts"] or len(jobs) > 64:
        raise ValueError("Missing session events or inconsistent job count.")
    first, last = events[0], events[-1]
    if (
        first["event"] != "started"
        or last["event"] != "finished"
        or first["detail"] != dict(version=VERSION, phase=trial["phase"], reset=reset)
        or not _valid(cal, VERSION, first["at"])
        or last["at"] - first["at"] != receipt["elapsed_s"]
    ):
        raise ValueError("Invalid session boundaries or calibration.")
    _check_reset(reset, cal, first["at"], None)
    grouped = {job["key"]: [] for job in jobs}
    index = 0
    for i, row in enumerate(events):
        if row["sid"] != trial["session"] or (
            i and (events[i - 1]["id"] + 1 != row["id"] or row["at"] < events[i - 1]["at"])
        ):
            raise ValueError("Discontinuous or out-of-order event journal.")
        if not 0 < i < len(events) - 1:
            continue
        if index >= len(jobs) or jobs[index]["key"] != row["key"]:
            raise ValueError("Events do not follow request order.")
        grouped[row["key"]].append(row)
        if row["event"] in ("cancelled", "completed", "discarded", "not_executed"):
            index += 1
    if index != len(jobs):
        raise ValueError("Unfinished job in closed trial.")
    for job in jobs:
        rows = grouped[job["key"]]
        names = [r["event"] for r in rows]
        if (
            names[0] != "queued"
            or rows[0]["at"] != job["queued_at"]
            or rows[0]["detail"] != dict(action=job["action"], cost_s=job["cost_s"])
            or names[-1] != job["status"]
        ):
            raise ValueError("Mismatched receipt.")
        if job["status"] == "cancelled":
            if (
                job["started_at"] is not None
                or job["record"] is not None
                or any(name != "claim_rejected" for name in names[1:-1])
            ):
                raise ValueError("Invalid pre-execution cancellation.")
            continue
        claims = [r for r in rows if r["event"] == "running"]
        if (
            len(claims) != 1
            or claims[0]["at"] != job["started_at"]
            or not _valid(cal, claims[0]["detail"]["version"], job["started_at"])
            or job["version"] != VERSION
        ):
            raise ValueError("Invalid execution claim.")
        if job["status"] == "completed":
            if (
                not _valid(cal, VERSION, job["ended_at"])
                or job["ended_at"] > rows[-1]["at"]
                or job["ended_at"] < job["started_at"]
                or rows[-1]["detail"].get("version") != VERSION
            ):
                raise ValueError("Invalid measurement time or version.")
        elif "uncertain" not in names or not rows[-1]["detail"].get("evidence"):
            raise ValueError("Missing evidence for disputed work.")


def verify_receipt(receipt):
    """Recompute the public ledger, controls, sensor draws and score from a simulation receipt."""
    if receipt.get("schema") != "instrumentzero.diagnostic-trial/1":
        raise ValueError("Unsupported trial record.")
    trial = receipt["trial"]
    if trial["status"] != "finished" or trial["source_kind"] != "simulation":
        raise ValueError("Only completed simulation receipts have reproducible sensor draws.")
    _check_events(receipt)
    cfg = trial["generator"]
    if cfg["version"] != VERSION or receipt["calibration"]["version"] != VERSION:
        raise ValueError("Unknown calibration or simulation version.")
    case = scenario(cfg["seed"], trial["phase"], cfg["kind"])
    records, spent, seen = [], 0, set()
    for job in receipt["jobs"]:
        if job["sid"] != trial["session"] or job["key"] in seen:
            raise ValueError("Wrong trial or repeated request key.")
        seen.add(job["key"])
        action = job["action"]
        if job["cost_s"] != MENU[action].cost_s or action not in available(records, case.gauges, spent):
            raise ValueError("Invalid menu or charge.")
        if job["status"] in ("cancelled", "not_executed"):
            continue
        if job["status"] == "completed":
            record = case.read(action, records, spent)
            if job["record"] != record or job["version"] != VERSION or job["observed_version"] != VERSION:
                raise ValueError("Observed readings or calibration differ from the simulation.")
            records.append(record)
        elif job["status"] != "discarded":
            raise ValueError("Unexpected job disposition.")
        spent += job["cost_s"]
    validate_evidence(trial["submission"], records)
    result = score(trial["submission"], case.truth())
    if (
        records != trial["records"]
        or spent != trial["spent_s"]
        or trial["budget_s"] != BUDGET
        or trial["remaining_s"] != BUDGET - spent
        or spent > BUDGET
        or result != trial["result"]
    ):
        raise ValueError("Measurements, cost or result do not match the receipt.")
    return dict(
        source_kind="simulation",
        verified=True,
        spent_s=spent,
        score=result["score"],
        diagnosis=trial["submission"]["diagnosis"],
        correct=result["correct"],
    )
