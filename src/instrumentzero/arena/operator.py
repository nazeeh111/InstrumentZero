"""Trusted local operator. There is no device driver or participant-accessible control route."""

from __future__ import annotations

from statistics import fmean

from .protocol import MENU, observation, valid_number
from .scoring import DECISIONS
from .service import new_ticket

# Screening limits for the simulation protocol. A reviewed device-specific
# envelope and an operator are still required for a physical session.
SETUP_KEYS = {
    "rig_id",
    "operator_id",
    "checker_id",
    "specimen_id",
    "setup_review",
    "calibration",
    "reset",
    "reference",
    "gauges",
    "force_limit_n",
    "intervention_log",
}


def _identifier(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 160 or not value.isprintable():
        raise ValueError("Provide a bounded identifier or evidence reference.")
    return value


def start_supervised(broker, phase, setup):
    """Validate operator declarations. Strings cannot establish physical independence."""
    if not isinstance(setup, dict) or set(setup) != SETUP_KEYS:
        raise ValueError("Invalid supervised setup fields. See the operator protocol.")
    for key in ("rig_id", "operator_id", "checker_id", "specimen_id", "setup_review", "intervention_log"):
        _identifier(setup[key])
    if setup["operator_id"] == setup["checker_id"]:
        raise ValueError("A separate checker must adjudicate the reference.")
    if type(setup["gauges"]) is not bool or not valid_number(setup["force_limit_n"], 0.8, 0.8):
        raise ValueError("This menu requires a reviewed limit of 0.8 N. No load is authorized by software.")
    reference = setup["reference"]
    if not isinstance(reference, dict) or set(reference) != {
        "truth",
        "stiffness_n_m",
        "standard_uncertainty_n_m",
        "method",
        "raw_record",
        "instrument_id",
    }:
        raise ValueError("Supply an independent stiffness reference with evidence and uncertainty.")
    for key in ("method", "raw_record", "instrument_id"):
        _identifier(reference[key])
    if (
        reference["instrument_id"] == setup["rig_id"]
        or not valid_number(reference["stiffness_n_m"], 25, 250)
        or not valid_number(reference["standard_uncertainty_n_m"], 1e-9, 250)
        or _identifier(reference["truth"]) not in DECISIONS
        or (not setup["gauges"] and reference["truth"] != "unresolved")
    ):
        raise ValueError("Invalid or unidentifiable reference.")
    cal = setup["calibration"]
    if not isinstance(cal, dict) or set(cal) != {"version", "valid_from", "expires", "evidence"}:
        raise ValueError("Provide versioned calibration and evidence.")
    _identifier(cal["evidence"])
    context = dict(
        mode="supervised", setup=setup, reference={**reference, "source_kind": "operator declaration"}
    )
    return new_ticket(broker, phase, context, cal, setup["reset"], setup["gauges"])


def _pending(broker, sid, key):
    trial = broker.current()
    if not trial or trial["id"] != sid or not trial["pending"] or trial["pending"]["key"] != key:
        raise ValueError("No matching pending request. Inspect the existing receipt before proceeding.")
    return trial, trial["pending"]


def claim(broker, sid, key, version):
    trial, job = _pending(broker, sid, key)
    if trial["context"]["mode"] != "supervised":
        raise ValueError("Only supervised operations use manual claims.")
    claimed = broker.claim(sid, key, version)
    return dict(
        session=sid,
        key=key,
        action=claimed["action"],
        calibration_version=version,
        force_n=MENU[job["action"]].force_n,
        claimed_at=claimed["started_at"],
    )


def record(broker, sid, key, receipt):
    """Preserve rejected observations privately. Never turn a bad receipt into a retry."""
    trial, job = _pending(broker, sid, key)
    if trial["context"]["mode"] != "supervised" or job["status"] not in ("running", "uncertain"):
        raise ValueError("No claimed supervised measurement.")
    try:
        if not isinstance(receipt, dict) or set(receipt) != {
            "action",
            "raw_mm",
            "force_n",
            "captured_at",
            "calibration_version",
            "source",
            "session",
            "key",
        }:
            raise ValueError("Incomplete receipt.")
        if receipt["session"] != sid or receipt["key"] != key or receipt["action"] != job["action"]:
            raise ValueError("Observed request differs from claim.")
        action = job["action"]
        force = MENU[action].force_n
        actual = receipt["force_n"]
        if (force is None and actual is not None) or (
            force is not None and not valid_number(actual, max(0, force - 0.001), min(0.8, force + 0.001))
        ):
            raise ValueError("Observed load differs from the allowed force setting.")
        if not valid_number(receipt["captured_at"], job["started_at"], broker.clock()):
            raise ValueError("Observation is stale or in the future.")
        if receipt["calibration_version"] != job["version"]:
            raise ValueError("Observation used a different calibration.")
        _identifier(receipt["source"])
        raw = receipt["raw_mm"]
        if (
            not isinstance(raw, list)
            or len(raw) != (0 if action == "revise" else 4)
            or not all(valid_number(x, -4, 25) for x in raw)
        ):
            raise ValueError("Expected four bounded readings, or no readings for revision.")
        obs = observation(action, fmean(raw) if raw else None, trial["spent_s"] - job["cost_s"])
        obs.update(
            raw_mm=raw,
            calibration_version=job["version"],
            measured_force_n=actual,
            source=receipt["source"],
            captured_at=receipt["captured_at"],
        )
    except ValueError:
        broker.uncertain(sid, key, "Receipt failed operator validation")
        if isinstance(receipt, dict):
            # Quarantine the raw input without letting reconciliation promote it.
            broker.complete(sid, key, job["version"], {"rejected": receipt})
        raise
    return broker.complete(sid, key, job["version"], obs)
