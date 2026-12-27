"""Tests for the diagnostic engine, operating limits and evidence boundaries."""

import json
from dataclasses import replace

import numpy as np
import pytest

from instrumentzero.arena.inference import NOMINAL, forward, infer
from instrumentzero.arena.policies import choose
from instrumentzero.arena.protocol import BUDGET, MENU, POLICIES, available
from instrumentzero.arena.scoring import prediction, score, validate_submission
from instrumentzero.arena.simulator import make_case
from instrumentzero.arena.trial import run_trial, studio
from instrumentzero.cli import main


def read(case, actions):
    history = []
    for a in actions:
        history.append(case.read(a, history))
    return history


def test_rank_with_independent_readout_and_exact_twins():
    a, b = [make_case(31, condition="unresolved", twin=i) for i in (0, 1)]
    assert a.stiffness != b.stiffness
    actions = ["zero", "low", "mid", "high", "calibrate", "revise", "zero", "high", "mid", "low"]
    observed = read(a, actions)
    assert observed == read(b, actions)
    assert infer(observed).rank == 4
    assert infer(observed).estimate()["diagnosis"] == "unresolved"
    with pytest.raises(ValueError):
        b.read("mount", [])
    for gauge in ("reference", "mount"):
        checks = read(make_case(42), actions[:5] + [gauge])
        assert infer(checks).rank == 5
    for p in POLICIES:
        one, two = run_trial(a, p), run_trial(b, p)
        assert one["records"] == two["records"]
        assert one["estimate"] == two["estimate"]
        assert one["result"]["score"] == two["result"]["score"] == 100


def test_analytical_jacobian_and_rank():
    settings = [a for a in MENU if a != "revise"]
    params = (NOMINAL + [0.1, 2.0, 0.9, 1.5, 0.07])[None]
    mean, h = forward(params, settings)
    assert mean[0].tolist() == pytest.approx(
        [
            0.1,
            0.1 + 1.07 * (16.4 * 0.2 + 1.5 * 0.04),
            0.1 + 1.07 * (16.4 * 0.4 + 1.5 * 0.16),
            0.1 + 1.07 * (16.4 * 0.8 + 1.5 * 0.64),
            10.8,
            0.8 * 14.5 + 0.64 * 1.5,
            1.9 * 0.8,
        ]
    )
    for j, perturbation in enumerate(np.eye(5) * 1e-5):
        above = forward(params + perturbation, settings)[0]
        below = forward(params - perturbation, settings)[0]
        np.testing.assert_allclose((above - below) / 2e-5, h[:, :, j], atol=1e-8)


def test_studio_reveals_only_on_finish_and_refuses_bad_inputs():
    initial = dict(seed=42, actions=["zero", "mid", "high"], policy="contrast", finish=False)
    state = studio(initial)
    assert state["estimate"]["diagnosis"] == "unresolved"
    assert state["result"] is None and "truth" not in json.dumps(state)
    while state["recommendation"]["action"]:
        initial["actions"].append(state["recommendation"]["action"])
        state = studio(initial)
    complete = studio(dict(initial, finish=True))
    assert complete["result"]["truth"] == complete["estimate"]["diagnosis"] == "mount"
    assert complete["estimate"]["stiffness_n_m"] == pytest.approx(80, rel=0.02)
    assert complete["result"]["score"] > 85 and complete["spent_s"] <= BUDGET
    assert complete["recommendation"]["action"] is None
    assert all(not a["available"] for a in complete["actions"])
    for change in (
        {"phase": "final"},
        {"seed": True},
        {"seed": -1},
        {"policy": "predict"},
        {"actions": ["revise"] * 2},
        {"actions": ["zero"] * 13},
        {"actions": [{}]},
        {"actions": ["run_script"]},
        {"finish": "yes"},
    ):
        with pytest.raises(ValueError):
            studio({**initial, **change})


@pytest.mark.parametrize("policy", POLICIES)
def test_blind_replay_and_budget(policy):
    case = make_case(99, condition="model")
    run = run_trial(case, policy)
    history = []
    for row in run["records"]:
        offered = available(history, True)
        assert choose(history, offered, policy)[0] == row["action"]
        assert row["action"] in offered
        assert set(row) == {
            "action",
            "force_n",
            "sigma_mm",
            "cost_s",
            "end_s",
            "value_mm",
            "raw_mm",
            "calibration_version",
        }
        if row["action"] != "revise":
            assert np.mean(row["raw_mm"]) == pytest.approx(row["value_mm"])
        history.append(row)
    assert run["spent_s"] == sum(r["cost_s"] for r in history) <= 60
    assert run["result"] == score(prediction(run["estimate"]), case.truth())
    assert json.loads(json.dumps(run, allow_nan=False)) == run
    if policy == "contrast":
        assert "revise" in [r["action"] for r in history]


def test_insufficient_or_contradictory_data_do_not_force_a_cause():
    history = read(make_case(42), ["zero", "mid", "high", "calibrate", "reference", "zero"])
    history[-1]["value_mm"] += 1.0
    posterior = infer(history)
    assert posterior.bad_fit and posterior.estimate()["diagnosis"] == "unresolved"
    assert infer([]).estimate()["stiffness_n_m"] is None


def test_baselines_use_production_design_and_noise_is_paired(monkeypatch):
    from instrumentzero.arena import policies

    calls = []
    original = policies.acquisition

    def monitor(*args, **kwargs):
        calls.append(kwargs.get("objective", "target"))
        return original(*args, **kwargs)

    monkeypatch.setattr(policies, "acquisition", monitor)
    case = make_case(17, condition="sensor")
    run_trial(case, "target")
    assert "target" in calls
    run_trial(case, "information")
    assert "eig" in calls
    assert read(case, ["low", "mid"])[1]["raw_mm"] == read(case, ["mid"])[0]["raw_mm"]
    assert case.read("mid", [])["raw_mm"] != read(case, ["mid", "mid"])[1]["raw_mm"]
    changed = replace(case, compliance=case.compliance + 2)
    assert changed.read("zero", []) == case.read("zero", [])


def test_score_inputs_and_interval_loss():
    ref = {"truth": "mount", "stiffness_n_m": 80.0}
    a = dict(diagnosis="mount", confidence=0.97, stiffness_n_m=80, interval_n_m=[76, 84])
    result = score(a, ref)
    assert result["score"] == 97.5 and result["interval_covered"]
    assert score({**a, "diagnosis": "sensor"}, ref)["false_confident"]
    for change in (
        {"truth": "sensor"},
        {"diagnosis": "invented"},
        {"confidence": True},
        {"stiffness_n_m": np.nan},
        {"interval_n_m": [82, 79]},
        {"interval_n_m": None},
        {"diagnosis": "unresolved"},
    ):
        with pytest.raises(ValueError):
            validate_submission({**a, **change})


def test_cli_and_write_once(tmp_path):
    for cmd in ("run", "mechanics", "replay"):
        out = tmp_path / f"{cmd}.json"
        assert main(["arena", cmd, "--out", str(out)]) == 0
        original = out.read_bytes()
        result = json.loads(original)
        assert result["source_kind"] == ("recorded replay" if cmd == "replay" else "simulation")
        assert main(["arena", cmd, "--out", str(out)]) == 2
        assert out.read_bytes() == original
