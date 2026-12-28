"""Real, file-backed broker transactions. All instrument receipts are test inputs."""

import json
import sqlite3
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

from instrumentzero.arena import queue
from instrumentzero.arena.queue import Broker

CAL = {"version": "fixture-1", "valid_from": 100, "expires": 2000}
RESET = {"at": 1000, "zero_mm": 0, "span_mm": 10, "return_mm": 0}
MENU = {"zero": 3, "high": 8}
OBS = {"action": "high", "force_n": 0.8, "cost_s": 8, "value_mm": 11.1, "raw": [11, 11.1, 11.2]}
ACK = {"diagnosis": "unresolved"}


@pytest.fixture
def rig(tmp_path):
    now = [1000]
    b = Broker(tmp_path / "one rig.db", clock=lambda: now[0])
    return b, now


def start(b, reset=RESET, *, phase="development", **kwargs):
    return b.start("a", phase, {"mode": "simulated", "seed": 1}, CAL, reset, MENU, **kwargs)


def running(b):
    sid = start(b, budget_s=8)
    b.submit(sid, "a", "k", "high")
    b.claim(sid, "k", CAL["version"])
    return sid


def test_lost_acknowledgments_and_immutable_receipts(rig):
    b, now = rig
    sid = start(b, budget_s=8)
    queued = b.submit(sid, "a", "k", "high")
    assert b.submit(sid, "a", "k", "high") == queued
    with pytest.raises(ValueError, match="different action"):
        b.submit(sid, "a", "k", "zero")
    with pytest.raises(ValueError, match="outstanding"):
        b.submit(sid, "a", "another", "zero")
    now[0] += 1
    assert b.claim(sid, "k", CAL["version"])["status"] == "running"
    now[0] += 4
    completed = b.complete(sid, "k", CAL["version"], OBS)
    assert b.complete(sid, "k", CAL["version"], OBS) == completed == b.submit(sid, "a", "k", "high")
    with pytest.raises(ValueError, match="Conflicting"):
        b.complete(sid, "k", CAL["version"], {**OBS, "value_mm": 9.1})
    with pytest.raises(ValueError, match="budget"):
        b.submit(sid, "a", "later", "zero")
    snapshot = b.finish(sid, "a", ACK)
    assert snapshot == b.finish(sid, "a", ACK) == b.session(sid, "a")
    assert snapshot["records"] == [OBS] and snapshot["spent_s"] == 8
    assert not b.current()
    with pytest.raises(ValueError, match="closed"):
        b.finish(sid, "a", {"diagnosis": "specimen"})
    assert b.jobs(sid) == [completed] and completed["ended_at"] - completed["started_at"] == 4
    assert [e["event"] for e in b.events(sid)] == ["started", "queued", "running", "completed", "finished"]


def test_no_cross_owner_or_stale_trial_mutations(rig):
    b, now = rig
    sid = start(b)
    queued = b.submit(sid, "a", "k", "zero")
    for owner in ("b", "", None):
        for fn, tail in [
            (b.get, ["k"]),
            (b.cancel, ["k"]),
            (b.session, []),
            (b.submit, ["k", "zero"]),
            (b.finish, [ACK]),
        ]:
            with pytest.raises(ValueError):
                fn(sid, owner, *tail)
    assert b.get(sid, "a", "k") == queued
    stopped = b.abort(sid, "Operator stop")
    assert stopped["status"] == "aborted" and b.abort(sid, "Operator stop") == stopped
    with pytest.raises(ValueError):
        b.abort(sid, "Amend reason")
    now[0] += 1
    another = start(b, {**RESET, "at": now[0]}, phase="final")
    assert another != sid and b.current()["phase"] == "final"
    assert b.submit(sid, "a", "k", "zero")["status"] == "cancelled"
    with pytest.raises(ValueError):
        b.claim(sid, "k", CAL["version"])
    with pytest.raises(ValueError):
        b.submit(sid, "a", "later", "zero")
    assert b.submit(another, "a", "k", "zero")["status"] == "queued"
    assert b.cancel(another, "a", "k")["status"] == "cancelled"
    assert b.current()["spent_s"] == 0


def test_one_dispatch_when_workers_race(rig):
    b, _ = rig
    sid = start(b)
    barrier = Barrier(6)

    def worker(_):
        local = Broker(b.path, clock=b.clock)
        local.submit(sid, "a", "k", "high")
        barrier.wait(timeout=10)
        try:
            return local.claim(sid, "k", CAL["version"])["status"]
        except ValueError:
            return "refused"

    with ThreadPoolExecutor(max_workers=6) as pool:
        assert sorted(pool.map(worker, range(6))) == ["refused"] * 5 + ["running"]
    assert len(b.jobs(sid)) == 1 and b.current()["spent_s"] == 8


def test_same_rig_admits_exactly_one_concurrent_trial(rig):
    b, _ = rig
    barrier = Barrier(4)

    def attempt(_):
        barrier.wait(timeout=10)
        try:
            return start(b)
        except ValueError as exc:
            assert "in use" in str(exc)
            return None

    with ThreadPoolExecutor(max_workers=4) as pool:
        accepted = [sid for sid in pool.map(attempt, range(4)) if sid]
    assert accepted == [b.current()["id"]]


@pytest.mark.parametrize("outcome", ["completed", "discarded"])
def test_one_charged_revision_per_trial(rig, outcome):
    b, _ = rig
    sid = b.start("a", "development", {"mode": "simulated"}, CAL, RESET, {"revise": 4})
    b.submit(sid, "a", "cancel", "revise")
    b.cancel(sid, "a", "cancel")
    b.submit(sid, "a", "none", "revise")
    b.claim(sid, "none", CAL["version"])
    b.uncertain(sid, "none", "Process crashed")
    b.reconcile(sid, "none", "Worker never started revision", outcome="not_executed")
    b.submit(sid, "a", "once", "revise")
    b.claim(sid, "once", CAL["version"])
    if outcome == "completed":
        b.complete(sid, "once", CAL["version"], {"action": "revise", "value_mm": None})
    else:
        b.uncertain(sid, "once", "Output lost")
        b.reconcile(sid, "once", "Revision attempted, no output")
    assert b.submit(sid, "a", "once", "revise")["status"] == outcome
    with pytest.raises(ValueError, match="revision"):
        b.submit(sid, "a", "twice", "revise")
    assert b.current()["spent_s"] == 4


def test_request_cap_counts_cancellations_but_allows_replay(rig):
    b, _ = rig
    sid = start(b)
    for index in range(64):
        b.submit(sid, "a", str(index), "zero")
        b.cancel(sid, "a", str(index))
    with pytest.raises(ValueError, match="limit"):
        b.submit(sid, "a", "extra", "zero")
    assert b.submit(sid, "a", "63", "zero")["status"] == "cancelled"
    assert len(b.jobs(sid)) == 64 and b.finish(sid, "a", ACK)["spent_s"] == 0


def test_cancellation_racing_a_receipt_keeps_one_effect(rig):
    b, _ = rig
    sid = running(b)
    barrier = Barrier(2)

    def race(worker):
        barrier.wait(timeout=10)
        if worker == "cancel":
            return b.cancel(sid, "a", "k")["status"]
        return b.complete(sid, "k", CAL["version"], OBS)["status"]

    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = list(pool.map(race, ["cancel", "receipt"]))
    # If cancellation commits first, the late receipt must stay quarantined.
    # Otherwise the completed observation is immutable and remains scoreable.
    assert statuses in (["completed"] * 2, ["uncertain"] * 2)
    assert b.current()["records"] == ([OBS] if statuses[0] == "completed" else [])
    assert b.current()["spent_s"] == 8 and b.jobs(sid)[0]["record"] == OBS


def _lose_worker(b, sid, receipt=None):
    # Load just the production broker in a separate interpreter. Simulate a crash
    # outside the transaction, optionally after an external durable effect.
    subprocess.run(
        [
            sys.executable,
            "-c",
            """import os, runpy, sys
Broker = runpy.run_path(sys.argv[1])["Broker"]
Broker(sys.argv[2], clock=lambda:1000).claim(sys.argv[3], "k", "fixture-1")
if sys.argv[4]:
    with open(sys.argv[4], "x") as stream:
        stream.write(sys.argv[5])
        stream.flush()
        os.fsync(stream.fileno())
os._exit(0)
""",
            queue.__file__,
            str(b.path),
            sid,
            str(receipt) if receipt else "",
            json.dumps(OBS),
        ],
        check=True,
        timeout=45,
    )


def test_process_lost_after_claim_must_reconcile_before_any_repeat(rig):
    b, _ = rig
    sid = start(b, budget_s=8)
    b.submit(sid, "a", "k", "high")
    _lose_worker(b, sid)
    reopened = Broker(b.path, clock=b.clock)
    assert reopened.current()["pending"]["status"] == "running"
    with pytest.raises(ValueError):
        reopened.claim(sid, "k", CAL["version"])
    reopened.uncertain(sid, "k", "Worker stopped before acknowledgment.")
    for fn, args in [
        (start, [b]),
        (b.submit, [sid, "a", "new", "high"]),
        (b.abort, [sid, "release"]),
        (b.finish, [sid, "a", ACK]),
        (b.reconcile, [sid, "k", ""]),
    ]:
        with pytest.raises(ValueError):
            fn(*args)
    assert b.current()["spent_s"] == 8
    reopened.reconcile(sid, "k", "Executor stopped, no action in log 4", outcome="not_executed")
    assert b.current()["spent_s"] == 0
    assert b.submit(sid, "a", "k", "high")["status"] == "not_executed"
    assert b.submit(sid, "a", "new", "high")["status"] == "queued"


def test_discover_durable_effect_after_crash_without_repeating_it(rig, tmp_path):
    b, _ = rig
    sid = start(b, budget_s=8)
    b.submit(sid, "a", "k", "high")
    receipt = tmp_path / "observation.json"
    _lose_worker(b, sid, receipt)
    reopened = Broker(b.path, clock=b.clock)
    assert reopened.submit(sid, "a", "k", "high")["status"] == "running"
    assert json.loads(receipt.read_bytes()) == OBS
    reopened.uncertain(sid, "k", "Missing completion after worker exit")
    options = dict(outcome="completed", record=OBS, version=CAL["version"])
    first = reopened.reconcile(sid, "k", receipt.name, **options)
    assert first == b.reconcile(sid, "k", receipt.name, **options)
    with pytest.raises(ValueError):
        b.reconcile(sid, "k", "replacement", **options)
    assert b.current()["records"] == [OBS] and b.current()["spent_s"] == 8
    assert [entry["event"] for entry in b.events(sid)].count("completed") == 1
    with pytest.raises(ValueError):
        b.claim(sid, "k", CAL["version"])


def test_quarantined_empty_receipt_never_refunds_budget(rig):
    b, _ = rig
    sid = running(b)
    assert b.complete(sid, "k", CAL["version"], {})["status"] == "uncertain"
    with pytest.raises(ValueError):
        b.reconcile(sid, "k", "Receipt is empty", outcome="not_executed")
    b.reconcile(sid, "k", "Discard unusable observation")
    assert b.get(sid, "a", "k")["record"] == {} and b.current()["spent_s"] == 8


def test_clock_rollback_cannot_reactivate_expired_calibration(rig):
    b, now = rig
    sid = start(b)
    b.submit(sid, "a", "k", "high")
    for t in (CAL["expires"], 1001):
        now[0] = t
        with pytest.raises(ValueError, match="Calibration"):
            b.claim(sid, "k", CAL["version"])
    assert b.current()["spent_s"] == 0
    assert b.cancel(sid, "a", "k")["status"] == "cancelled"
    with pytest.raises(ValueError):
        b.finish(sid, "a", ACK)
    now[0] = CAL["expires"] + 1
    assert b.abort(sid, "Clock corrected")["status"] == "aborted"


def test_invalid_receipt_time_cannot_be_repaired_by_waiting(rig):
    b, now = rig
    sid = running(b)
    now[0] -= 1
    assert b.complete(sid, "k", CAL["version"], OBS)["status"] == "uncertain"
    now[0] += 2
    with pytest.raises(ValueError):
        b.reconcile(sid, "k", "Clock corrected later", outcome="completed", version=CAL["version"])
    assert b.reconcile(sid, "k", "Invalid time, discard")["status"] == "discarded"


def test_inflight_cancel_preserves_late_receipt_for_manual_review(rig):
    b, _ = rig
    sid = running(b)
    assert b.cancel(sid, "a", "k")["status"] == "uncertain"
    assert b.complete(sid, "k", CAL["version"], OBS)["status"] == "uncertain"
    assert not b.current()["records"] and b.current()["pending"]["record"] == OBS
    with pytest.raises(ValueError):
        b.reconcile(sid, "k", "Mistaken refund", outcome="not_executed")
    with pytest.raises(ValueError):
        b.reconcile(sid, "k", "Different data", outcome="completed", version=CAL["version"], record={})
    b.reconcile(sid, "k", "Log 10 confirms capture", outcome="completed", version=CAL["version"])
    assert b.current()["records"] == [OBS]
    assert b.cancel(sid, "a", "k")["status"] == "completed"


def test_version_and_expiry_checked_at_execution(rig):
    b, now = rig
    sid = start(b)
    b.submit(sid, "a", "k", "high")
    for at, version in [(1000, "other"), (CAL["expires"], CAL["version"])]:
        now[0] = at
        with pytest.raises(ValueError, match="Calibration"):
            b.claim(sid, "k", version)
    assert b.current()["spent_s"] == 0 and b.current()["pending"]["status"] == "queued"
    assert [e["event"] for e in b.events(sid)].count("claim_rejected") == 2
    b.abort(sid, "Replace calibration")
    with pytest.raises(ValueError, match="Calibration"):
        start(b)


@pytest.mark.parametrize(
    "version,delta,change",
    [
        ("wrong", 0, {}),
        (CAL["version"], 1000, {}),
        (CAL["version"], 0, {"cost_s": 1}),
        (CAL["version"], 0, {"action": "low"}),
        (CAL["version"], 0, {"calibration_version": "new"}),
    ],
)
def test_bad_observation_is_quarantined_and_still_costs_budget(rig, version, delta, change):
    b, now = rig
    sid = running(b)
    now[0] += delta
    raw = {**OBS, **change}
    assert b.complete(sid, "k", version, raw)["status"] == "uncertain"
    with pytest.raises(ValueError):
        b.reconcile(sid, "k", "Incorrect", outcome="completed", version=CAL["version"])
    assert b.reconcile(sid, "k", "Log 18 verifies rejected capture")["status"] == "discarded"
    assert b.jobs(sid)[0]["record"] == raw and not b.current()["records"]
    assert b.current()["spent_s"] == 8


@pytest.mark.parametrize(
    "change",
    [
        {"at": 1001},
        {"at": 699},
        {"zero_mm": 0.09},
        {"span_mm": 10.2},
        {"return_mm": 0.07},
        {"zero_mm": True},
        {"span_mm": float("nan")},
        {"at": None},
    ],
)
def test_reject_invalid_reset(rig, change):
    b, _ = rig
    with pytest.raises(ValueError):
        start(b, {**RESET, **change})
    assert b.current() is None


def test_reset_tracks_drift_and_carryover_between_trials(rig):
    b, now = rig
    sid = start(b, {**RESET, "zero_mm": 0.07, "return_mm": 0.07})
    b.finish(sid, "a", ACK)
    now[0] += 1
    with pytest.raises(ValueError, match="after releasing"):
        start(b)
    with pytest.raises(ValueError, match="drift"):
        start(b, {**RESET, "at": now[0], "zero_mm": -0.07, "return_mm": -0.07})
    assert start(b, {**RESET, "at": now[0]}) != sid


def test_foreign_database_is_left_untouched(tmp_path):
    path = tmp_path / "other.db"
    db = sqlite3.connect(path)
    db.execute("CREATE TABLE data(x)")
    db.execute("INSERT INTO data VALUES(42)")
    db.commit()
    db.close()
    before = path.read_bytes()
    with pytest.raises(ValueError, match="migration"):
        Broker(path)
    assert path.read_bytes() == before


def test_missing_store_during_use_is_never_silently_recreated(rig):
    b, _ = rig
    sid = running(b)
    moved = b.path.with_suffix(".backup")
    b.path.rename(moved)
    with pytest.raises(sqlite3.OperationalError):
        b.submit(sid, "a", "k", "high")
    assert not b.path.exists()
    moved.rename(b.path)
    assert b.current()["pending"]["status"] == "running"


def test_failed_json_publication_does_not_change_state(rig):
    b, _ = rig
    sid = running(b)
    before = b.current()
    for value in (float("nan"), "x" * 65536, object()):
        with pytest.raises(ValueError):
            b.complete(sid, "k", CAL["version"], {**OBS, "raw": value})
        assert b.current() == before
    b.uncertain(sid, "k", "Invalid observation")
    assert b.reconcile(sid, "k", "External error log 4")["status"] == "discarded"
