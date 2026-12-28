"""The optional Rust participant stays on the client side of the trial."""

import json
import runpy
import shutil
import subprocess
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

from instrumentzero.arena.queue import Broker
from instrumentzero.arena.service import audit, start_simulation, verify_receipt

EXAMPLE = Path(__file__).parents[1] / "examples" / "arena" / "rust"
BRIDGE = runpy.run_path(str(EXAMPLE / "play.py"))


def test_only_grid_means_and_offers_cross_the_bridge(monkeypatch):
    record = dict(
        action="zero", value_mm=0.125, raw_mm=[-1, 1], seed=42, ticket="private", path="/db", truth="sensor"
    )
    run = Mock(return_value=subprocess.CompletedProcess([], 0, b"reference\n"))
    monkeypatch.setattr(subprocess, "run", run)
    choices = ["reference", "revise", "high", "low", "high", "bad\nmount"]
    assert BRIDGE["decide"](Path("/policy dir/spring"), [record], choices) == "reference"
    assert run.call_args.args == (["/policy dir/spring"],)
    options = run.call_args.kwargs
    assert options["input"] == b"zero=0.125 high reference\n"
    assert options["env"] == {} and not options.get("shell")
    assert options["check"] and 0 < options["timeout"] <= 5


@pytest.mark.parametrize("value", [None, True, "1\nreference", float("nan"), float("inf"), 26])
def test_rejects_bad_measurements(value):
    with pytest.raises(ValueError):
        BRIDGE["request_line"]([dict(action="zero", value_mm=value)], ["mid"])


@pytest.mark.parametrize("reply", [b"mount\n", b"zero\nmid\n", b"x" * 256 + b"\n", b"nominal 0.7 nan 1 2\n"])
def test_rejects_bad_decisions(monkeypatch, reply):
    monkeypatch.setattr(subprocess, "run", Mock(return_value=subprocess.CompletedProcess([], 0, reply)))
    with pytest.raises(ValueError):
        BRIDGE["decide"](Path("/policy"), [], ["zero"])


@pytest.mark.skipif(shutil.which("rustc") is None, reason="optional Rust compiler unavailable")
def test_rust_policy_on_service_and_fresh_reset(tmp_path):
    build = ["rustc", "--edition=2021", "-D", "warnings", str(EXAMPLE / "policy.rs")]
    tests = tmp_path / "unit"
    binary = tmp_path / "spring policy"
    subprocess.run([*build, "--test", "-o", tests], check=True)
    subprocess.run([tests], check=True)
    subprocess.run([*build, "-o", binary], check=True)

    broker = Broker(tmp_path / "rig.sqlite")
    runs = []
    for index, seed in enumerate((42, 0, 42)):
        ticket = start_simulation(broker, seed=seed)
        path = tmp_path / f"{index}.ticket.json"
        path.write_text(json.dumps(ticket), encoding="utf-8")
        command = [
            sys.executable,
            EXAMPLE / "play.py",
            "--binary",
            binary,
            "--ticket",
            path,
            "--local",
            broker.path,
        ]
        result = subprocess.check_output(command, timeout=60)
        assert ticket["token"].encode() not in result
        state = json.loads(result)
        assert state["status"] == "finished" and state["result"]["correct"]
        receipt = audit(broker, ticket["session"])
        assert verify_receipt(receipt)["score"] == state["result"]["score"]
        if seed == 0:
            assert state["submission"] == dict(
                diagnosis="unresolved", confidence=0, stiffness_n_m=None, interval_n_m=None
            )
            assert not state["records"] and state["spent_s"] == 0
        else:
            answer = state["submission"]
            assert answer["diagnosis"] == "mount" and state["spent_s"] == 44
            assert answer["interval_n_m"][0] < 80 < answer["interval_n_m"][1]
            runs.append(receipt)
    first, last = runs
    assert first["reset"]["at"] < last["reset"]["at"]
    assert first["trial"]["session"] != last["trial"]["session"]
    for key in ("records", "submission", "result"):
        assert first["trial"][key] == last["trial"][key]
