"""One SQLite file per rig. Only a successful, fresh claim permits a measurement.

This is the trusted supervisor's store. Never expose whole rows, condition
metadata or quarantined observations through a participant-facing API.
"""

from __future__ import annotations

import json
import math
import secrets
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

_APP = 0x495A5155  # IZQU
_VERSION = 1
_MAX_JOBS = 64
_PENDING = "status IN ('queued','running','uncertain')"
_CHARGED = "status NOT IN ('queued','cancelled','not_executed')"
_SCHEMA = (
    """CREATE TABLE trials(
        id TEXT PRIMARY KEY, owner TEXT NOT NULL, phase TEXT NOT NULL, status TEXT NOT NULL,
        context TEXT NOT NULL, calibration TEXT NOT NULL, reset TEXT NOT NULL, costs TEXT NOT NULL,
        budget_s INTEGER NOT NULL, started_at REAL NOT NULL, ended_at REAL, submission TEXT)""",
    "CREATE UNIQUE INDEX active_rig ON trials(status) WHERE status='active'",
    """CREATE TABLE jobs(
        sid TEXT REFERENCES trials(id), key TEXT, action TEXT NOT NULL, cost_s INTEGER NOT NULL,
        status TEXT NOT NULL, queued_at REAL NOT NULL, started_at REAL, ended_at REAL,
        version TEXT, observed_version TEXT, record TEXT, PRIMARY KEY(sid,key))""",
    f"CREATE UNIQUE INDEX reserved_rig ON jobs(sid) WHERE {_PENDING}",
    """CREATE TABLE events(
        id INTEGER PRIMARY KEY, sid TEXT REFERENCES trials(id), key TEXT,
        event TEXT NOT NULL, at REAL NOT NULL, detail TEXT NOT NULL)""",
    "CREATE INDEX history ON events(sid,id)",
)


def _tag(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 256 or not value.isprintable():
        raise ValueError("Expected a nonempty, bounded label or evidence reference.")
    return value


def _number(value):
    if type(value) not in (float, int) or not -1e15 < value < 1e15 or not math.isfinite(value):
        raise ValueError("Expected a finite measurement or epoch time.")
    return value


def _json(value):
    if not isinstance(value, dict):
        raise ValueError("Expected a JSON object.")
    try:
        raw = json.dumps(value, allow_nan=False, sort_keys=True, separators=(",", ":"))
    except (TypeError, RecursionError) as exc:
        raise ValueError("Invalid JSON object.") from exc
    if len(raw) > 65536:
        raise ValueError("Object exceeds 64 KiB.")
    return raw


def _decode(row, *fields):
    if row is None:
        raise ValueError("Unknown trial or request.")
    obj = dict(row)
    for name in fields:
        if obj[name] is not None:
            obj[name] = json.loads(obj[name])
    return obj


def _valid(cal, version, now):
    return version == cal["version"] and cal["valid_from"] <= now < cal["expires"]


def check_reset_pair(last, ended_at, reset):
    """Apply the same between-trial bounds at admission and in offline replay."""
    if reset["at"] <= ended_at:
        raise ValueError("Measure reset after releasing the previous trial.")
    if max(abs(reset[k] - last[k]) for k in ("zero_mm", "span_mm")) > 0.10:
        raise ValueError("Between-trial drift exceeds reset limits.")


def _check_reset(reset, cal, now, previous):
    at, zero, span, back = (_number(reset.get(k)) for k in ("at", "zero_mm", "span_mm", "return_mm"))
    if not 0 <= now - at <= 300 or at < cal["valid_from"]:
        raise ValueError("A fresh reset under the current calibration is required.")
    if max(abs(zero), abs(back)) > 0.08 or abs(span - zero - 10) > 0.12 or abs(back - zero) > 0.06:
        raise ValueError("Zero, span or return after unloading is outside reset limits.")
    if previous:
        check_reset_pair(json.loads(previous["reset"]), previous["ended_at"], reset)


def _log(db, sid, key, event, at, **detail):
    db.execute("INSERT INTO events VALUES(NULL,?,?,?,?,?)", (sid, key, event, at, _json(detail)))


def _last_detail(db, sid, key):
    row = db.execute(
        "SELECT detail FROM events WHERE sid=? AND key IS ? ORDER BY id DESC LIMIT 1", (sid, key)
    ).fetchone()
    return json.loads(row[0]) if row else {}


def _clock_ok(db, sid, now):
    # Count rejected dispatches too. Rewinding a host clock must never
    # reactivate an expired calibration. Stops and late receipts still log.
    latest = db.execute("SELECT MAX(at) FROM events WHERE sid=?", (sid,)).fetchone()[0]
    return latest is not None and now >= latest


def _trial(db, sid, owner=None):
    row = db.execute("SELECT * FROM trials WHERE id=?", (_tag(sid),)).fetchone()
    if owner is not None and (not row or row["owner"] != _tag(owner)):
        raise ValueError("Unknown trial or request.")
    trial = _decode(row, "context", "calibration", "reset", "costs", "submission")
    trial["spent_s"] = db.execute(
        f"SELECT COALESCE(sum(cost_s),0) FROM jobs WHERE sid=? AND {_CHARGED}",
        (sid,),
    ).fetchone()[0]
    return trial


def _job(db, sid, key):
    return _decode(
        db.execute("SELECT * FROM jobs WHERE sid=? AND key=?", (_tag(sid), _tag(key))).fetchone(), "record"
    )


def _pending(db, sid):
    row = db.execute(f"SELECT * FROM jobs WHERE sid=? AND {_PENDING}", (sid,)).fetchone()
    return _decode(row, "record") if row else None


def _snapshot(db, trial):
    sid = trial["id"]
    trial["pending"] = _pending(db, sid)
    trial["attempts"] = db.execute("SELECT COUNT(*) FROM jobs WHERE sid=?", (sid,)).fetchone()[0]
    trial["revision_charged"] = (
        db.execute(f"SELECT 1 FROM jobs WHERE sid=? AND action='revise' AND {_CHARGED}", (sid,)).fetchone()
        is not None
    )
    trial["records"] = [
        json.loads(r[0])
        for r in db.execute(
            "SELECT record FROM jobs WHERE sid=? AND status='completed' ORDER BY rowid", (sid,)
        )
    ]
    return trial


def _matches(trial, job, version, record, now):
    return (
        _valid(trial["calibration"], version, now)
        and job["started_at"] <= now
        and record.get("action") == job["action"]
        and record.get("calibration_version", version) == version
        and type(record.get("cost_s", 0)) is int
        and record.get("cost_s", job["cost_s"]) == job["cost_s"]
    )


class Broker:
    """Thread-safe through short, independent SQLite transactions. No I/O with instruments."""

    def __init__(self, path, *, clock=time.time):
        self.path = Path(path).absolute()
        self.clock = clock
        with self._transaction(write=True, initialize=True):
            pass

    @contextmanager
    def _transaction(self, *, write=False, initialize=False):
        uri = self.path.as_uri() + ("?mode=rwc" if initialize else "?mode=rw")
        db = sqlite3.connect(uri, uri=True, isolation_level=None, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("PRAGMA synchronous=FULL")
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            app = db.execute("PRAGMA application_id").fetchone()[0]
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if (
                initialize
                and not app
                and not version
                and not db.execute("SELECT 1 FROM sqlite_schema").fetchone()
            ):
                for statement in _SCHEMA:
                    db.execute(statement)
                db.execute(f"PRAGMA application_id={_APP}")
                db.execute(f"PRAGMA user_version={_VERSION}")
            elif (app, version) != (_APP, _VERSION):
                raise ValueError("Unrecognized broker database. No migration was performed.")
            yield db
            db.commit()
        finally:
            db.close()  # rolls back any uncommitted transaction

    def start(self, owner, phase, context, calibration, reset, costs, budget_s=60):
        inputs = tuple(map(_json, (context, calibration, reset, costs)))
        if phase not in ("development", "final") or context.get("mode") not in ("simulated", "supervised"):
            raise ValueError("Specify the trial phase and acquisition mode.")
        if type(budget_s) is not int or not 1 <= budget_s <= 3600 or not costs:
            raise ValueError("Supply a positive integer budget up to one hour and a bounded menu.")
        for action, cost in costs.items():
            _tag(action)
            if type(cost) is not int or not 1 <= cost <= 3600:
                raise ValueError("Action costs must be positive integer seconds up to one hour.")
        version = _tag(calibration.get("version"))
        for k in ("valid_from", "expires"):
            _number(calibration.get(k))
        sid = secrets.token_urlsafe(24)
        with self._transaction(write=True) as db:
            now = _number(self.clock())
            if db.execute("SELECT 1 FROM trials WHERE status='active'").fetchone():
                raise ValueError("Rig is in use.")
            if not _valid(calibration, version, now):
                raise ValueError("Calibration is not in force.")
            last = db.execute("SELECT reset,ended_at FROM trials ORDER BY rowid DESC LIMIT 1").fetchone()
            _check_reset(reset, calibration, now, last)
            db.execute(
                "INSERT INTO trials VALUES(?,?,?,'active',?,?,?,?,?,?,NULL,NULL)",
                (sid, _tag(owner), phase, *inputs, budget_s, now),
            )
            _log(db, sid, None, "started", now, phase=phase, version=version, reset=reset)
        return sid

    def current(self):
        with self._transaction() as db:
            row = db.execute("SELECT id FROM trials WHERE status='active'").fetchone()
            return _snapshot(db, _trial(db, row[0])) if row else None

    def session(self, sid, owner):
        with self._transaction() as db:
            return _snapshot(db, _trial(db, sid, _tag(owner)))

    def closed(self, sid):
        """Supervisor readback after a submission or an irrevocable abort."""
        with self._transaction() as db:
            trial = _trial(db, sid)
            if trial["status"] not in ("finished", "aborted"):
                raise ValueError("Close the trial before exporting an audit.")
            return _snapshot(db, trial)

    def events(self, sid):
        with self._transaction() as db:
            rows = db.execute("SELECT * FROM events WHERE sid=? ORDER BY id", (_tag(sid),))
            return [_decode(r, "detail") for r in rows]

    def jobs(self, sid):
        with self._transaction() as db:
            rows = db.execute("SELECT * FROM jobs WHERE sid=? ORDER BY rowid", (_tag(sid),))
            return [_decode(r, "record") for r in rows]

    def get(self, sid, owner, key):
        with self._transaction() as db:
            _trial(db, sid, _tag(owner))
            return _job(db, sid, key)

    def submit(self, sid, owner, key, action):
        with self._transaction(write=True) as db:
            trial = _trial(db, sid, _tag(owner))
            if db.execute("SELECT 1 FROM jobs WHERE sid=? AND key=?", (sid, _tag(key))).fetchone():
                job = _job(db, sid, key)
                if job["action"] != action:
                    raise ValueError("Request key already used for a different action.")
                return job
            if trial["status"] != "active" or _pending(db, sid):
                raise ValueError("Trial is closed or has an outstanding request.")
            # Replays above still work at either limit. A cancellation keeps its
            # idempotency key but does not use the single model revision.
            if db.execute("SELECT COUNT(*) FROM jobs WHERE sid=?", (sid,)).fetchone()[0] >= _MAX_JOBS:
                raise ValueError("Trial request limit reached.")
            if (
                action == "revise"
                and db.execute(
                    f"SELECT 1 FROM jobs WHERE sid=? AND action='revise' AND {_CHARGED}", (sid,)
                ).fetchone()
            ):
                raise ValueError("Trial already used its model revision.")
            cost = trial["costs"].get(_tag(action))
            if not cost or trial["spent_s"] + cost > trial["budget_s"]:
                raise ValueError("Action unavailable or over budget.")
            now = _number(self.clock())
            if not _clock_ok(db, sid, now):
                raise ValueError("Clock moved backwards. Verify the rig clock before queuing work.")
            db.execute(
                "INSERT INTO jobs(sid,key,action,cost_s,status,queued_at) VALUES(?,?,?,?,'queued',?)",
                (sid, key, action, cost, now),
            )
            _log(db, sid, key, "queued", now, action=action, cost_s=cost)
            return _job(db, sid, key)

    def claim(self, sid, key, version):
        """One-time permission to act. A second claim never returns a dispatch."""
        with self._transaction(write=True) as db:
            trial, job = _trial(db, sid), _job(db, sid, key)
            if trial["status"] != "active" or job["status"] != "queued":
                raise ValueError("Request is not queued on the active rig.")
            now = _number(self.clock())
            if _valid(trial["calibration"], _tag(version), now) and _clock_ok(db, sid, now):
                db.execute(
                    "UPDATE jobs SET status='running',started_at=?,version=? WHERE sid=? AND key=?",
                    (now, version, sid, key),
                )
                _log(db, sid, key, "running", now, version=version)
                return _job(db, sid, key)
            _log(db, sid, key, "claim_rejected", now, version=version)
        raise ValueError("Calibration version or execution time is invalid.")

    def complete(self, sid, key, version, record):
        """A late or contradictory receipt is retained but excluded from scoring."""
        raw = _json(record)
        with self._transaction(write=True) as db:
            trial, job = _trial(db, sid), _job(db, sid, key)
            if job["record"] is not None:
                if job["observed_version"] != version or _json(job["record"]) != raw:
                    raise ValueError("Conflicting receipt for recorded action.")
                return job
            if trial["status"] != "active" or job["status"] not in ("running", "uncertain"):
                raise ValueError("Request was never started or has been closed.")
            now = _number(self.clock())
            valid = _matches(trial, job, _tag(version), record, now) and _clock_ok(db, sid, now)
            status = "completed" if valid and job["status"] == "running" else "uncertain"
            db.execute(
                "UPDATE jobs SET status=?,observed_version=?,record=?,ended_at=? WHERE sid=? AND key=?",
                (status, version, raw, now, sid, key),
            )
            _log(db, sid, key, status, now, version=version, matched=valid)
            return _job(db, sid, key)

    def cancel(self, sid, owner, key):
        return self._stop(sid, key, "Participant cancellation", _tag(owner))

    def uncertain(self, sid, key, reason):
        return self._stop(sid, key, _tag(reason), None)

    def _stop(self, sid, key, reason, owner):
        with self._transaction(write=True) as db:
            _trial(db, sid, owner)
            job = _job(db, sid, key)
            if job["status"] not in ("queued", "running"):
                return job
            if owner is None and job["status"] == "queued":
                raise ValueError("Cannot mark an unclaimed request uncertain.")
            status = "cancelled" if job["status"] == "queued" else "uncertain"
            now = _number(self.clock())
            db.execute(
                "UPDATE jobs SET status=?,ended_at=? WHERE sid=? AND key=?",
                (status, now if status == "cancelled" else None, sid, key),
            )
            _log(db, sid, key, status, now, reason=reason)
            return _job(db, sid, key)

    def reconcile(self, sid, key, evidence, *, outcome="discarded", record=None, version=None):
        """Supervisor adjudication. Only documented non-execution restores a debit."""
        _tag(evidence)
        with self._transaction(write=True) as db:
            trial, job = _trial(db, sid), _job(db, sid, key)
            if outcome not in ("completed", "not_executed", "discarded"):
                raise ValueError("An uncertain request and explicit disposition are required.")
            last = _last_detail(db, sid, key)
            if job["status"] != "uncertain":
                # A lost acknowledgment may be checked with the same disposition.
                if (
                    job["status"] == outcome
                    and last == {"evidence": evidence, "version": version}
                    and (record is None or (outcome == "completed" and _json(record) == _json(job["record"])))
                ):
                    return job
                raise ValueError("An uncertain request and explicit disposition are required.")
            now = _number(self.clock())
            if not _clock_ok(db, sid, now):
                raise ValueError("Clock moved backwards. Verify the rig clock before adjudication.")
            if outcome == "completed":
                if job["record"] is not None:
                    if record is not None and _json(record) != _json(job["record"]):
                        raise ValueError("Evidence cannot replace an existing receipt.")
                    if version != job["observed_version"]:
                        raise ValueError("Evidence must match the observed calibration.")
                    if not last.get("matched"):
                        raise ValueError("Invalid execution receipt cannot be released for scoring.")
                    record = job["record"]
                if record is None:
                    raise ValueError(
                        "Missing receipt. Use operator record --reading before reconciling as completed."
                    )
                raw = _json(record)
                if not _matches(trial, job, _tag(version), record, now):
                    raise ValueError("Receipt or calibration cannot be verified.")
                db.execute(
                    "UPDATE jobs SET record=?,observed_version=? WHERE sid=? AND key=?",
                    (raw, version, sid, key),
                )
            elif (
                record is not None
                or version is not None
                or (outcome == "not_executed" and job["record"] is not None)
            ):
                raise ValueError("Contradictory evidence for disposition.")
            db.execute(
                "UPDATE jobs SET status=?,ended_at=COALESCE(ended_at,?) WHERE sid=? AND key=?",
                (outcome, now, sid, key),
            )
            _log(db, sid, key, outcome, now, evidence=evidence, version=version)
            return _job(db, sid, key)

    def finish(self, sid, owner, submission):
        return self._close(sid, _tag(owner), _json(submission), None)

    def abort(self, sid, reason):
        return self._close(sid, None, None, _tag(reason))

    def _close(self, sid, owner, submission, reason):
        with self._transaction(write=True) as db:
            trial = _trial(db, sid, owner)
            if trial["status"] == "finished" and _json(trial["submission"]) == submission:
                return _snapshot(db, trial)
            if trial["status"] == "aborted" and reason == _last_detail(db, sid, None).get("reason"):
                return _snapshot(db, trial)
            if trial["status"] != "active":
                raise ValueError("Trial already closed.")
            pending = _pending(db, sid)
            now = _number(self.clock())
            if not _clock_ok(db, sid, now):
                raise ValueError("Clock moved backwards. Verify the rig clock before release.")
            if pending:
                if submission is not None or pending["status"] != "queued":
                    raise ValueError("Resolve outstanding work before releasing the rig.")
                db.execute(
                    "UPDATE jobs SET status='cancelled',ended_at=? WHERE sid=? AND key=?",
                    (now, sid, pending["key"]),
                )
                _log(db, sid, pending["key"], "cancelled", now, reason=reason)
            status = "aborted" if submission is None else "finished"
            db.execute(
                "UPDATE trials SET status=?,submission=?,ended_at=? WHERE id=?",
                (status, submission, now, sid),
            )
            _log(db, sid, None, status, now, reason=reason)
            return _snapshot(db, _trial(db, sid))
