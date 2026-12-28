"""Check the pulse model, controlled interventions and paired analysis."""

from __future__ import annotations

import importlib
from pathlib import Path

import numpy as np
import pytest

from instrumentzero.arena import bracket, decay
from instrumentzero.arena.conditions import generate, load_history, with_history
from instrumentzero.arena.kernel import TIMES, exposures, schedule_rows
from instrumentzero.arena.protocol import MENU, available
from instrumentzero.arena.scenarios import factorial_case
from instrumentzero.arena.scoring import prediction
from instrumentzero.arena.trial import run_trial


def test_finite_memory_is_a_convolution_of_pulses():
    rows = schedule_rows([*bracket.SCHEDULE, "zero"])
    for row in rows:
        row["force_n"] = MENU[row["action"]].force_n
    design = exposures(rows, (12,))[0]
    for i, row in enumerate(rows):
        if row["action"] not in ("reference", "mount"):
            assert design[i, 1] == pytest.approx(load_history(rows[:i], row["end_s"] - row["cost_s"], 12))
    assert design[2, 1] == pytest.approx(0.8)
    assert design[7, 1] == pytest.approx(0.914, abs=0.001)
    assert load_history(rows[:7], 49, 12, inherit=False) == 0
    assert design[8, 1] == pytest.approx(design[7, 1] * np.exp(-5 / 12))
    assert np.all(design[4:6] == 0)
    a = schedule_rows(["high", "revise", "zero"])
    x = exposures(a, (0, 12))
    assert np.allclose(x[:, -1, 1], [0.8, 0.8 * np.exp(-4 / 12)])
    with pytest.raises(ValueError):
        load_history(rows, 1, 12)
    with pytest.raises(ValueError):
        load_history([], 0, 0)


def test_six_second_pulse_noise_and_gauge_match_across_laws():
    base = factorial_case(275, "final", "mount+model", (True, False, True))
    cases = [base, with_history(base, (12,)), with_history(base, (12,), False), with_history(base, (2, 30))]
    paths = []
    for case in cases:
        rows = []
        for a in bracket.SCHEDULE:
            rows.append(case.read(a, rows))
        paths.append(rows)
    for path, case in zip(paths, cases, strict=True):
        assert path[:3] == paths[0][:3]
        assert path[4:6] == paths[0][4:6]
        assert case.truth()["reference"] == base.reference()
    assert paths[0][7] == paths[2][7]
    delta = np.subtract(paths[1][7]["raw_mm"], paths[2][7]["raw_mm"])
    assert np.allclose(delta, base.memory_mm_per_n * load_history(paths[1][:7], 49, 12))


def test_nuisance_fit_reduces_to_the_frozen_bracket():
    for seed in (0, 7, 113):
        case = generate(seed, kind="relaxation")
        rows = run_trial(case, "bracket")["records"]
        single = decay.fit(rows, (0,))
        for a, b in zip((single.mass, single.centers, single.cov), bracket._fit(rows)[:3], strict=True):
            np.testing.assert_allclose(a, b, atol=1e-10)
        assert single.estimate(rows)["diagnosis"] == bracket.estimate(rows)["diagnosis"]
        assert np.array_equal(exposures(rows)[0], bracket.design(rows)[1])
    assert decay.decide([], available([], False))["diagnosis"] == "unresolved"


def test_order_is_generated_without_condition_data(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "scripts"))
    design = importlib.import_module("design_order")
    assert sorted(decay.ORDER) == sorted(bracket.SCHEDULE)
    assert design.search() == decay.ORDER
    assert len(design.design_score(decay.ORDER)) == len(TIMES)
    assert min(design.design_score(decay.ORDER)) > min(design.design_score(bracket.SCHEDULE))


def test_locked_draw_has_disjoint_seeds_and_replays_public_actions(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "scripts"))
    tests = importlib.import_module("relaxation_study")
    dev = list(tests.draw(321, 1, "development"))
    final = list(tests.draw(324, 1, "final"))
    assert len(dev) == 80 and len(final) == 160
    assert {item[-1].seed for item in dev}.isdisjoint(item[-1].seed for item in final)
    for subset in (dev, final):
        for item in (subset[3], subset[-1]):
            trial = tests.evaluate(item)
            for name, outcome in trial["outcomes"].items():
                rows = [trial["readings"][i] for i in outcome["steps"]]
                assert 54 <= rows[-1]["end_s"] <= 60
                if name in ("bracket", "decay"):
                    actual = run_trial(item[-1], name)
                    assert actual["records"] == rows
                    assert outcome["submission"] == prediction(actual["estimate"])
    with pytest.raises(ValueError):
        tests.analyze([trial], 1, "final")


def test_new_scenario_hides_history_until_submission_and_reproduces(tmp_path):
    from instrumentzero.arena.client import Client, policy
    from instrumentzero.arena.queue import Broker
    from instrumentzero.arena.service import audit, dispatch, start_simulation, verify_receipt
    from instrumentzero.arena.trial import studio

    broker = Broker(tmp_path / "test.sqlite")
    ticket = start_simulation(broker, kind="relaxation", phase="final")

    def check(auth, command):
        response = dispatch(broker, auth, command)
        assert not {"history", "seed", "truth", "generator", "reference"}.intersection(response)
        assert response["result"] is None
        return response

    state = Client(ticket, transport=check).play(policy("decay"))
    assert state["status"] == "finished" and state["spent_s"] <= 60
    receipt = audit(broker, ticket["session"])
    assert verify_receipt(receipt)["verified"]
    truth = receipt["trial"]["result"]["history"]
    assert len(truth["decay_times_s"]) <= 2
    truth["drift_mm_per_min"] += 0.02
    with pytest.raises(ValueError):
        verify_receipt(receipt)

    request = dict(seed=3, policy="decay", kind="relaxation", actions=list(decay.ORDER))
    earlier = studio(dict(request, finish=False))
    later = studio(dict(request, finish=True))
    assert earlier["result"] is None and later["result"]["history"]["memory_mm_per_n"] < 0
    assert earlier["estimate"] == later["estimate"] and earlier["records"] == later["records"]


def test_seven_policy_comparisons_remain_readable_and_changed_scores_fail():
    from instrumentzero.arena.trial import compare
    from instrumentzero.arena.verification import verify

    legacy = compare(42, "standard", legacy=True)
    assert "format" not in legacy
    assert verify(legacy, None)["policies"] == 7
    latest = compare(3, "relaxation")
    assert verify(latest, None)["policies"] == 8
    latest["comparisons"].pop()
    with pytest.raises(ValueError):
        verify(latest, None)
    with pytest.raises(ValueError):
        compare(3, "relaxation", legacy=True)
