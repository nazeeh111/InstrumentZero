"""The service must keep answers private and never imply that a lost reply undoes an action."""

import json
import threading
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from io import BytesIO

import pytest

from instrumentzero.arena import operator
from instrumentzero.arena.client import Client, policy
from instrumentzero.arena.commands import demo
from instrumentzero.arena.queue import Broker
from instrumentzero.arena.service import audit, start_simulation, verify_receipt
from instrumentzero.arena.transport import encode, make_server, parse, remote, respond, serve_stream
from instrumentzero.arena.verification import verify_demo
from instrumentzero.cli import main

ABSTAIN = dict(diagnosis="unresolved", confidence=0, stiffness_n_m=None, interval_n_m=None)


@pytest.fixture
def rig(tmp_path):
    # A deterministic operator clock, separate from the simulated cost clock.
    clock = [1_000_000.0]
    broker = Broker(tmp_path / "slot.sqlite", clock=lambda: clock[0])
    return broker, clock


def direct(broker, ticket):
    def exchange(auth, command):
        code, reply = respond(broker, encode(dict(ticket=auth, command=command)))
        obj = parse(reply)
        if code != 200:
            raise ValueError(obj["error"])
        return obj

    return Client(ticket, transport=exchange)


def setup(now):
    return dict(
        rig_id="test-fixture",
        operator_id="op1",
        checker_id="check2",
        specimen_id="s2",
        setup_review="review-002",
        intervention_log="not-released",
        gauges=True,
        force_limit_n=0.8,
        calibration=dict(version="gauge-1", valid_from=now - 60, expires=now + 600, evidence="cert-test"),
        reset=dict(at=now, zero_mm=0.01, span_mm=10.02, return_mm=0.02),
        reference=dict(
            truth="mount",
            stiffness_n_m=80,
            standard_uncertainty_n_m=0.05,
            method="test-method",
            raw_record="private-fixture",
            instrument_id="independent-test",
        ),
    )


def test_demo_runs_policy_through_fresh_process_and_reset():
    data = demo(42, "standard", "contrast")
    assert data["matched_after_reset"] and data["summary"]["score"] > 85
    assert all(verify_receipt(row["receipt"]) == data["summary"] for row in data["runs"])
    a, b = (row["receipt"] for row in data["runs"])
    assert a["trial"]["session"] != b["trial"]["session"]
    assert a["reset"]["at"] < b["reset"]["at"]
    assert "token" not in json.dumps(data)
    assert verify_demo(data)["matched_after_reset"] is True

    # The individual resets pass, but they cannot represent consecutive
    # sessions on the same instrument. Change the event copies as well.
    for receipt, offset in ((a, -0.06), (b, 0.06)):
        receipt["reset"].update(zero_mm=offset, span_mm=10 + offset, return_mm=offset)
        receipt["events"][0]["detail"]["reset"] = dict(receipt["reset"])
        assert verify_receipt(receipt)["verified"]
    with pytest.raises(ValueError, match="Between-trial drift"):
        verify_demo(data)


def test_client_server_no_answer_key_or_privileged_verbs(rig):
    b, _ = rig
    ticket = start_simulation(b, phase="final")
    sid = ticket["session"]
    c = direct(b, ticket)
    initial = c.status()
    assert initial["phase"] == "final" and len(initial["records"]) == 0
    with pytest.raises(ValueError):
        audit(b, sid)
    for op in (
        "reset",
        "start",
        "setup",
        "audit",
        "claim",
        "complete",
        "secret",
        "execute",
        "score",
        "operator",
    ):
        with pytest.raises(ValueError):
            c.send(op)
    for change in ({"seed": 0}, {"phase": "development"}, {"action": "zero"}, {"time": 0}):
        with pytest.raises(ValueError):
            c.send("status", **change)
    with pytest.raises(ValueError):
        direct(b, dict(ticket, token="0" * 43)).status()
    with pytest.raises(ValueError):
        direct(b, dict(ticket, session="other")).status()
    done = c.play(policy("contrast"))
    assert done["status"] == "finished"
    for state in (initial, done):
        assert state["result"] is None
        assert not set(state).intersection(
            {"context", "reset", "seed", "owner", "truth", "kind", "reference"}
        )
        assert all("truth" not in r and "seed" not in r for r in state["records"])
    with pytest.raises(ValueError):
        c.request("mid", "new")
    with pytest.raises(ValueError):
        c.finish(dict(ABSTAIN, stiffness_n_m=60, interval_n_m=[60, 61]))
    assert c.finish(done["submission"]) == done
    original = audit(b, sid)
    assert verify_receipt(original)["verified"]
    for changed in ("result", "charge", "measurement", "key", "calibration", "reset", "events", "version"):
        corrupt = deepcopy(original)
        if changed == "result":
            corrupt["trial"]["result"]["score"] += 0.1
        elif changed == "charge":
            corrupt["trial"]["spent_s"] = 0
        elif changed == "measurement":
            corrupt["jobs"][0]["record"]["raw_mm"][0] += 0.1
        elif changed == "key":
            corrupt["jobs"][1]["key"] = corrupt["jobs"][0]["key"]
        elif changed == "calibration":
            corrupt["calibration"]["expires"] = 1
        elif changed == "reset":
            corrupt["reset"]["return_mm"] = 5
        elif changed == "events":
            corrupt["events"].pop(1)
        else:
            corrupt["trial"]["generator"]["version"] = "wrong"
        with pytest.raises(ValueError):
            verify_receipt(corrupt)


def test_idempotency_under_concurrent_submit_and_lost_reply(rig):
    b, clock = rig
    ticket = start_simulation(b, seed=42)
    c = direct(b, ticket)
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(lambda _: c.request("high", "same"), range(8)))
    recovered = direct(Broker(b.path, clock=lambda: clock[0]), ticket)
    assert recovered.lookup("same")["job"]["status"] == "completed"
    assert len(recovered.status()["records"]) == 1 and recovered.status()["spent_s"] == 6
    with pytest.raises(ValueError):
        recovered.request("zero", "same")
    assert recovered.cancel("same")["job"]["status"] == "completed"
    recovered.play(policy("fixed"))
    clock[0] += 10
    another = start_simulation(b, seed=42)
    assert direct(b, another).status()["spent_s"] == 0
    with pytest.raises(ValueError):
        recovered.request("low", "stale")


def test_stream_limits_and_strict_json(rig):
    b, _ = rig
    t = start_simulation(b, seed=12)
    for body in [
        b"{}",
        b"[]",
        b'"bad"',
        b'{"ticket": 0, "ticket": 2}',
        b'{"x":NaN}',
        b'{"a":1e9999}',
        b"1" * 5000,
    ]:
        assert respond(b, body)[0] in (413, 422)
    out = BytesIO()
    line = encode({"ticket": t, "command": {"op": "status"}})
    serve_stream(b, BytesIO(line + b"\n" + line + b"\n"), out)
    assert [parse(row) for row in out.getvalue().splitlines()] == [direct(b, t).status()] * 2
    for url in ("http://example.org", "https://user@host", "file:///tmp", "https://example.com/redirect"):
        with pytest.raises(ValueError):
            remote(url, t, {"op": "status"})


def test_loopback_policy_and_reset(tmp_path):
    b = Broker(tmp_path / "http.sqlite")
    with make_server(b, 0) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            origin = f"http://127.0.0.1:{server.server_port}"
            runs = []
            for _ in range(2):
                t = start_simulation(b, seed=42)
                c = Client(t, url=origin)
                result = c.play(policy("contrast"))
                assert result["status"] == "finished" and result["result"]["correct"]
                runs.append(result["result"]["score"])
                assert runs[-1] == verify_receipt(audit(b, t["session"]))["score"]
            assert runs[0] == runs[1]
        finally:
            server.shutdown()
            thread.join(timeout=3)


def test_overdue_claim_and_supervised_disconnect(rig):
    b, clock = rig
    t = operator.start_supervised(b, "final", setup(clock[0]))
    sid = t["session"]
    c = direct(b, t)
    result = c.play(policy("contrast"))
    assert result["pending"]["status"] == "queued"
    assert "private-fixture" not in json.dumps(result) and "not-released" not in json.dumps(result)
    key = result["pending"]["key"]
    assert c.cancel(key)["spent_s"] == 0
    c.request("high", "b")
    claim = operator.claim(b, sid, "b", "gauge-1")
    assert c.cancel("b")["pending"]["status"] == "uncertain"
    with pytest.raises(ValueError):
        c.finish(ABSTAIN)
    raw = dict(
        session=sid,
        key="b",
        action="high",
        force_n=0.8,
        calibration_version="gauge-1",
        captured_at=clock[0],
        source="private-capture",
        raw_mm=[10.0, 10.1, 10.1, 10.2],
    )
    assert operator.record(b, sid, "b", raw)["status"] == "uncertain"
    assert not c.status()["records"]
    assert claim["action"] == "high"
    b.reconcile(sid, "b", "confirmed", outcome="completed", version="gauge-1")
    state = c.lookup("b")
    assert state["records"][0]["value_mm"] == pytest.approx(10.1)
    assert "private-capture" not in json.dumps(state)
    c.request("low", "c")
    clock[0] += 600
    with pytest.raises(ValueError):
        operator.claim(b, sid, "c", "gauge-1")
    assert c.cancel("c")["spent_s"] == 6
    assert c.finish(ABSTAIN)["result"] is None
    assert audit(b, sid)["trial"]["result"]["source_kind"] == "operator declaration"


@pytest.mark.parametrize(
    "bad",
    [
        dict(force_n=0.81),
        dict(force_n=-1),
        dict(raw_mm=[1, 2]),
        dict(action="low"),
        dict(captured_at=0),
        dict(calibration_version="expired"),
        dict(key="a2"),
    ],
)
def test_quarantine_bad_observations_and_no_automatic_refund(rig, bad):
    b, clock = rig
    t = operator.start_supervised(b, "development", setup(clock[0]))
    sid = t["session"]
    c = direct(b, t)
    c.request("high", "a")
    operator.claim(b, sid, "a", "gauge-1")
    raw = dict(
        session=sid,
        key="a",
        action="high",
        force_n=0.8,
        calibration_version="gauge-1",
        captured_at=clock[0],
        source="bad-capture",
        raw_mm=[10, 10, 10, 10],
    )
    with pytest.raises(ValueError):
        operator.record(b, sid, "a", {**raw, **bad})
    state = c.status()
    assert state["pending"]["status"] == "uncertain" and state["records"] == []
    assert "bad-capture" not in json.dumps(state)
    with pytest.raises(ValueError):
        b.reconcile(sid, "a", "cannot promote", outcome="completed", version="gauge-1")
    with pytest.raises(ValueError):
        b.reconcile(sid, "a", "no refund", outcome="not_executed")
    b.reconcile(sid, "a", "discarded out of bounds", outcome="discarded")
    assert c.status()["spent_s"] == 6


def test_supervision_preconditions_and_ticket_preservation(tmp_path, rig):
    b, clock = rig
    for invalid in ({"checker_id": "op1"}, {"force_limit_n": 1.0}, {"reference": {}}, {"setup_review": ""}):
        with pytest.raises(ValueError):
            operator.start_supervised(b, "development", {**setup(clock[0]), **invalid})
    assert b.current() is None
    with pytest.raises(ValueError):
        start_simulation(b, phase="final", seed=42)
    ticket = tmp_path / "once.ticket.json"
    ticket.write_bytes(b"original")
    assert main(["arena", "start", "--ticket", str(ticket), "--store", str(b.path)]) == 2
    assert ticket.read_bytes() == b"original" and not b.current()


def test_unsupported_stiffness_and_model_refused_even_on_custom_clients(rig):
    b, _ = rig
    client = direct(b, start_simulation(b, seed=42))
    answer = dict(diagnosis="model", confidence=0.98, stiffness_n_m=80, interval_n_m=[78, 83])
    with pytest.raises(ValueError, match="five independent"):
        client.finish(answer)
    for i, a in enumerate(("low", "mid", "zero", "high", "high")):
        client.request(a, f"x{i}")
    with pytest.raises(ValueError, match="five independent"):
        client.finish(answer)
    client.request("mount", "base")
    client.request("calibrate", "scale")
    with pytest.raises(ValueError, match="revision"):
        client.finish(answer)
    client.request("revise", "rev")
    assert not client.finish(answer)["result"]["correct"]


def test_unresolved_guess_and_empty_answer_are_distinct():
    from instrumentzero.arena.scoring import score

    reference = dict(truth="unresolved", stiffness_n_m=80)
    guess = dict(ABSTAIN, stiffness_n_m=80, interval_n_m=[79, 81])
    assert not score(guess, reference)["correct"]
    assert score(ABSTAIN, reference)["correct"]


def test_manual_key_collision_never_loops(rig):
    b, _ = rig
    client = direct(b, start_simulation(b, seed=42))
    client.request("mid", "step-2")
    with pytest.raises(ValueError, match="already used"):
        client.play(lambda records, choices: "mid")
    assert client.status()["attempts"] == 1
