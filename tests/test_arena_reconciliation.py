"""Recover synthetic supervised readings through the CLI and the participant's stdio service."""

import json
import time

import pytest
from test_arena_service import setup as supervised_setup

from instrumentzero.arena.queue import Broker
from instrumentzero.cli import main


@pytest.fixture
def arena(capsys):
    def run(*args, error=None):
        code = main(["arena", *map(str, args)])
        out, err = capsys.readouterr()
        if error is not None:
            assert code == 2 and not out and error in err
            return
        assert code == 0, err
        return json.loads(out)

    return run


def test_recovered_reading_cannot_be_silently_refunded_or_released(arena, tmp_path):
    setup = tmp_path / "setup.json"
    setup.write_text(json.dumps(supervised_setup(time.time())))
    store, ticket = tmp_path / "rig.sqlite", tmp_path / "ticket.json"
    started = arena("start", "--setup", setup, "--store", store, "--ticket", ticket)
    sid = started["session"]
    broker = Broker(store)

    def participant(op, **fields):
        body = json.dumps(dict(op=op, key="a", **fields))
        reply = arena("send", "--ticket", ticket, "--local", store, body)
        for private in ("private-fixture", "private-reading", "private-proof", "private-incident"):
            assert private not in json.dumps(reply)
        return reply

    def operator(operation, *args, error=None):
        return arena(
            "operator", operation, "--store", store, f"--session={sid}", "--key", "a", *args, error=error
        )

    assert participant("request", action="low")["pending"]["status"] == "queued"
    claim = operator("claim", "--version", "gauge-1")
    operator("uncertain", "--evidence", "private-incident")
    reading = tmp_path / "recovered.json"
    reading.write_text(
        json.dumps(
            dict(
                session=sid,
                key="a",
                action="low",
                calibration_version="gauge-1",
                captured_at=claim["claimed_at"],
                source="private-reading",
                force_n=0.2,
                raw_mm=[2, 2, 2, 2],
            )
        )
    )
    evidence = ("--evidence", "private-proof", "--outcome")
    complete = (*evidence, "completed", "--version", "gauge-1")
    before = broker.events(sid), broker.jobs(sid)
    for flags in ((*evidence, "not_executed"), (*evidence, "discarded"), complete):
        operator("reconcile", *flags, "--reading", reading, error="operator record --reading")
    operator("reconcile", *complete, error="operator record --reading")
    assert (broker.events(sid), broker.jobs(sid)) == before
    held = participant("lookup")
    assert held["spent_s"] == 5 and held["pending"]["status"] == "uncertain"
    assert held["records"] == [] and held["remaining_s"] == 55

    assert operator("record", "--reading", reading)["status"] == "uncertain"
    operator("reconcile", *evidence, "not_executed", error="Contradictory evidence")
    assert participant("lookup") == held
    assert broker.jobs(sid)[0]["record"]["source"] == "private-reading"
    assert operator("reconcile", *complete)["status"] == "completed"
    events = broker.events(sid)
    assert operator("reconcile", *complete)["status"] == "completed"
    assert broker.events(sid) == events
    released = participant("lookup")
    assert released["spent_s"] == 5 and released["pending"] is None
    assert [row["value_mm"] for row in released["records"]] == [2]


def test_operator_rejects_ambiguous_scope_before_mutation(arena, tmp_path):
    store, ticket = tmp_path / "rig.sqlite", tmp_path / "ticket.json"
    sid = arena("start", "--store", store, "--ticket", ticket, "--seed", 42)["session"]
    common = ("--store", store, f"--session={sid}")
    initial = arena("operator", "inspect", *common)
    assert initial["session"] == sid
    arena("operator", "inspect", "--store", store, "--session", "stale", error="--session")
    arena("operator", "abort", *common, "--evidence", "incident", "--key", "a", error="--key")
    for operation, flags, error in [
        ("claim", ["--version", "v", "--evidence", "proof"], "--evidence"),
        ("record", ["--reading", "file", "--version", "v"], "--version"),
        ("uncertain", ["--evidence", "proof", "--outcome", "discarded"], "--outcome"),
        ("reconcile", ["--evidence", "proof"], "--outcome"),
        ("reconcile", ["--evidence", "proof", "--outcome", "completed"], "--version"),
        ("reconcile", ["--evidence", "proof", "--outcome", "not_executed", "--version", "v"], "--version"),
    ]:
        arena("operator", operation, *common, "--key", "a", *flags, error=error)
    assert arena("operator", "inspect", *common) == initial
    assert [event["event"] for event in Broker(store).events(sid)] == ["started"]


def test_operator_never_overwrites_a_disposition(capsys):
    with pytest.raises(SystemExit) as exc:
        main(
            [
                "arena",
                "operator",
                "reconcile",
                "--store",
                "db",
                "--outcome",
                "completed",
                "--outcome",
                "not_executed",
            ]
        )
    assert exc.value.code == 2 and "only once" in capsys.readouterr().err
