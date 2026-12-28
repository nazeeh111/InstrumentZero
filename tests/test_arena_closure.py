"""Replay the broker's closed history and keep failed slots out of scoring."""

import json
from copy import deepcopy

import pytest
from test_arena_service import setup as supervised_setup

from instrumentzero.arena import operator
from instrumentzero.arena.queue import Broker
from instrumentzero.arena.scenarios import scenario
from instrumentzero.arena.service import audit, dispatch, owner_id, start_simulation, verify_receipt
from instrumentzero.arena.simulator import VERSION
from instrumentzero.cli import main

ABSTAIN = dict(diagnosis="unresolved", confidence=0, stiffness_n_m=None, interval_n_m=None)


def test_cli_checks_complete_service_receipt(tmp_path):
    path = tmp_path / "trial.json"
    store = str(tmp_path / "queue.sqlite")
    ticket = tmp_path / "ticket.json"
    assert main(["arena", "start", "--store", store, "--ticket", str(ticket), "--seed", "42"]) == 0
    sid = json.loads(ticket.read_text())["session"]
    assert main(["arena", "play", "--local", store, "--ticket", str(ticket), "--policy", "contrast"]) == 0
    assert main(["arena", "audit", "--store", store, f"--session={sid}", "--out", str(path)]) == 0
    assert main(["arena", "verify", str(path)]) == 0
    original = json.loads(path.read_text())
    for mutate in (
        lambda r: r["events"][0].update(key="unexpected"),
        lambda r: r["events"][-1].update(key="unexpected"),
        lambda r: r["events"][-1]["detail"].update(reason="unexpected"),
        lambda r: r["events"][3]["detail"].update(matched=False),
        lambda r: r["events"][3]["detail"].update(matched=1),
        lambda r: r["events"][3]["detail"].update(evidence="invented"),
        lambda r: r["trial"].update(pending={"status": "running"}),
        lambda r: r["trial"].pop("pending"),
        lambda r: r["events"][1].pop("at"),
        lambda r: r["trial"].update(job=r["jobs"][0]),
        lambda r: r["trial"]["actions"][0].update(available=True),
        lambda r: r.update(supervised_setup={}),
        lambda r: r["jobs"][0].update(ended_at=r["jobs"][0]["started_at"] - 1),
        lambda r: r["trial"]["result"].update(correct=1),
    ):
        edited = deepcopy(original)
        mutate(edited)
        with pytest.raises(ValueError):
            verify_receipt(edited)
    bogus = original["events"]
    bogus.insert(3, dict(bogus[2], event="cancelled_by_mistake"))
    for i, row in enumerate(bogus, 1):
        row["id"] = i
    changed = tmp_path / "invented.json"
    changed.write_text(json.dumps(original))
    assert main(["arena", "verify", str(changed)]) == 2


@pytest.fixture
def slot(tmp_path):
    now = [1000.0]
    broker = Broker(tmp_path / "queue.sqlite", clock=lambda: now[0])
    ticket = start_simulation(broker, seed=42)
    return broker, ticket["session"], owner_id(ticket["token"]), now


@pytest.mark.parametrize("route", ["recovered", "late", "invalid", "discarded", "not_executed", "rollback"])
def test_reconciled_histories(slot, route):
    broker, sid, owner, now = slot
    broker.submit(sid, owner, "before", "zero")
    with pytest.raises(ValueError):
        broker.claim(sid, "before", "wrong")
    broker.cancel(sid, owner, "before")
    broker.submit(sid, owner, "after", "high")
    with pytest.raises(ValueError):
        broker.claim(sid, "after", "wrong")
    broker.claim(sid, "after", VERSION)
    record = scenario(42).read("high", [])
    now[0] += 1
    if route != "invalid":
        broker.uncertain(sid, "after", "worker stopped")
    if route == "invalid":
        broker.complete(sid, "after", "wrong", record)
    elif route == "rollback":
        now[0] -= 0.5
        broker.complete(sid, "after", VERSION, record)
    elif route == "late":
        broker.complete(sid, "after", VERSION, record)
    now[0] += 1
    if route in ("recovered", "late"):
        broker.reconcile(
            sid,
            "after",
            "verified",
            outcome="completed",
            version=VERSION,
            record=record if route == "recovered" else None,
        )
    else:
        broker.reconcile(
            sid, "after", "investigated", outcome="not_executed" if route == "not_executed" else "discarded"
        )
    broker.finish(sid, owner, ABSTAIN)
    saved = audit(broker, sid)
    assert verify_receipt(saved)["spent_s"] == (0 if route == "not_executed" else 6)
    for corrupt in (
        lambda r: r["jobs"][0].update(observed_version=VERSION),
        lambda r: r["events"][2]["detail"].update(version=VERSION),
        lambda r: r["events"][-2]["detail"].update(evidence=" "),
        lambda r: r["jobs"][1].update(ended_at=1000),
        lambda r: r["jobs"][1].update(
            record=record if r["jobs"][1]["record"] is None else None, observed_version=VERSION
        ),
    ):
        edited = deepcopy(saved)
        corrupt(edited)
        with pytest.raises(ValueError):
            verify_receipt(edited)
    if route in ("late", "invalid", "rollback"):
        edited = deepcopy(saved)
        detail = edited["events"][-3]["detail"]
        detail["matched"] = not detail["matched"]
        with pytest.raises(ValueError):
            verify_receipt(edited)


def test_discarded_model_revision_still_blocks_new_attempt(slot):
    broker, sid, owner, _ = slot
    broker.submit(sid, owner, "first", "revise")
    broker.claim(sid, "first", VERSION)
    broker.uncertain(sid, "first", "interrupted")
    broker.reconcile(sid, "first", "confirmed stopped")
    broker.submit(sid, owner, "second", "zero")
    broker.cancel(sid, owner, "second")
    broker.finish(sid, owner, ABSTAIN)
    saved = audit(broker, sid)
    assert verify_receipt(saved)["spent_s"] == 4
    saved["jobs"][1].update(action="revise", cost_s=4)
    saved["events"][-3]["detail"].update(action="revise", cost_s=4)
    with pytest.raises(ValueError, match="menu"):
        verify_receipt(saved)


def test_aborted_cli_audit_is_private_and_unscored(tmp_path, capsys):
    store = str(tmp_path / "closed.sqlite")
    ticket = tmp_path / "ticket.json"
    path = tmp_path / "aborted.json"
    assert main(["arena", "start", "--store", store, "--ticket", str(ticket), "--seed", "42"]) == 0
    auth = json.loads(ticket.read_text())
    sid, token = auth["session"], auth["token"]
    args = ["--store", store, f"--session={sid}"]
    broker = Broker(store)
    broker.submit(sid, owner_id(token), "interrupted", "zero")
    assert main(["arena", "audit", *args, "--out", str(path)]) == 2
    assert not path.exists()
    assert main(["arena", "operator", "abort", *args, "--evidence", "incident-7"]) == 0
    capsys.readouterr()
    assert main(["arena", "audit", *args, "--out", str(path)]) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["saved"] and summary["status"] == "aborted"
    raw = path.read_text()
    assert token not in raw and owner_id(token) not in raw
    saved = json.loads(raw)
    assert saved["schema"] == "instrumentzero.aborted-trial/1"
    trial = saved["trial"]
    assert trial["status"] == "aborted"
    assert trial["submission"] is trial["result"] is trial["pending"] is None
    assert [r["event"] for r in saved["events"]] == ["started", "queued", "cancelled", "aborted"]
    assert saved["events"][-1]["detail"] == {"reason": "incident-7"}
    assert saved["jobs"][0]["status"] == "cancelled" and trial["spent_s"] == 0
    assert saved == audit(Broker(store), sid)
    assert main(["arena", "verify", str(path)]) == 2


def test_failed_supervised_observation_stays_in_private_archive(tmp_path):
    now = 1000.0
    broker = Broker(tmp_path / "operator.sqlite", clock=lambda: now)
    setup = supervised_setup(now)
    ticket = operator.start_supervised(broker, "final", setup)
    sid = ticket["session"]
    dispatch(broker, ticket, dict(op="request", key="failed", action="high"))
    operator.claim(broker, sid, "failed", "gauge-1")
    rejected = {"source": "private-incident", "action": "high"}
    with pytest.raises(ValueError, match="Incomplete receipt"):
        operator.record(broker, sid, "failed", rejected)
    broker.reconcile(sid, "failed", "private-report", outcome="discarded")
    broker.abort(sid, "private-stop")
    public = dispatch(broker, ticket, dict(op="status"))
    assert public["result"] is None and not public["records"] and "private-" not in json.dumps(public)
    saved = audit(Broker(broker.path), sid)
    assert saved["trial"] == public
    assert saved["supervised_setup"] == setup
    assert saved["jobs"][0]["record"] == {"rejected": rejected}
    assert saved["events"][-2]["detail"]["evidence"] == "private-report"
    assert saved["events"][-1]["detail"]["reason"] == "private-stop"
    assert ticket["token"] not in json.dumps(saved) and owner_id(ticket["token"]) not in json.dumps(saved)
    with pytest.raises(ValueError, match="Aborted"):
        verify_receipt(saved)
