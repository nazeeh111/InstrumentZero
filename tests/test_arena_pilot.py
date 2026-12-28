"""Probe accounting, client-boundary failure injection and report privacy."""

import hashlib
import importlib.util
import json
from contextlib import contextmanager
from pathlib import Path

import pytest

from instrumentzero.arena.queue import Broker
from instrumentzero.arena.service import dispatch

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("arena_pilot", ROOT / "scripts" / "arena_pilot.py")
pilot = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(pilot)


def test_real_child_service_probe_schedule_and_reconnect(tmp_path, monkeypatch):
    output = tmp_path / "cold"
    original = pilot.local
    launches = []

    @contextmanager
    def observe(store):
        plan = json.loads((output / "plan.json").read_bytes())
        assert len(plan["probes"]) == 5 and plan["phase"] == "development"
        launches.append(store)
        with original(store) as send:
            yield send

    monkeypatch.setattr(pilot, "local", observe)
    report = pilot.rehearse(output)
    assert sorted(p.name for p in output.iterdir()) == ["plan.json", "report.json"]
    assert json.loads((output / "report.json").read_bytes()) == report
    assert json.loads((output / "plan.json").read_bytes()) == report["plan"]
    assert report["plan"]["independent_users"] == report["plan"]["physical_measurements"] == 0
    digest = hashlib.sha256((ROOT / "scripts" / "arena_pilot.py").read_bytes()).hexdigest()
    assert report["plan"]["source_sha256"]["arena_pilot.py"] == digest
    assert len(launches) == 7 and len(set(launches)) == 1
    assert report["passed"] and report["admissions"] == 6
    summary = report["ordinary"]
    assert summary["failed"] == summary["exchange_errors"] == summary["policy_errors"] == 0
    assert summary["scheduled"] == summary["successful"] == 5
    assert summary["dropped_replies"] == 0
    assert summary["peak_sampled_database_bytes"] > 0
    assert summary["calls"] == sum(probe["calls"] for probe in report["probes"])
    assert summary["wall_s"] == pytest.approx(sum(p["wall_s"] for p in report["probes"]))
    assert all(0 < p["cold_status_wall_s"] <= p["wall_s"] for p in report["probes"])
    assert summary["wall_s"] > 0 and summary["client_cpu_s"] >= 0
    assert summary["children_cpu_s"] is None or summary["children_cpu_s"] >= 0
    first, last = report["probes"][0], report["probes"][-1]
    drill = report["recovery"]
    assert first["score"] == last["score"] == drill["score"]
    assert first["actions"] == last["actions"] == drill["actions"]
    assert first["simulated_cost_s"] == last["simulated_cost_s"] == drill["simulated_cost_s"]
    assert first["verified_receipt"] and last["verified_reset"] and drill["verified_receipt"]
    assert drill["dropped_replies"] == 1 and drill["exchange_errors"] == 0
    assert len({row["policy"] for row in report["probes"]}) == 2
    for marker in ("token", "session", "owner", "ticket", str(tmp_path)):
        assert marker not in json.dumps(report)
    prior = (output / "report.json").read_bytes()
    with pytest.raises(FileExistsError):
        pilot.rehearse(output)
    assert (output / "report.json").read_bytes() == prior


@pytest.mark.parametrize("failure", ["exchange", "policy"])
def test_failed_probe_and_later_blocked_admissions_remain_counted(tmp_path, monkeypatch, failure):
    @contextmanager
    def offline(store):
        def send(ticket, command):
            if failure == "exchange":
                raise OSError(f"private {ticket} {store}")
            return dispatch(Broker(store), ticket, command)

        yield send

    def broken_policy(_):
        raise RuntimeError("private client exception")

    monkeypatch.setattr(pilot, "local", offline)
    monkeypatch.setattr(pilot, "policy", broken_policy)
    result = pilot.rehearse(tmp_path / "failure")
    totals = result["ordinary"]
    assert totals["scheduled"] == totals["failed"] == 5 and totals["success_fraction"] == 0
    first = "initial_status" if failure == "exchange" else "policy"
    assert totals["failures_by_stage"] == {first: 1, "admission": 4}
    assert totals["exchange_errors"] == int(failure == "exchange")
    assert totals["policy_errors"] == int(failure == "policy")
    assert not result["passed"] and result["admissions"] == 1
    assert result["recovery"]["failure_stage"] == "admission"
    assert all(word not in json.dumps(result) for word in ("private", "token", str(tmp_path)))
