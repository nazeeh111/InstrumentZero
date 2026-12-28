"""The follow-up design controls both chronological and previous-load bias."""

import importlib
import json
from pathlib import Path

import numpy as np
import pytest

from instrumentzero.arena import bracket
from instrumentzero.arena.protocol import BUDGET, available
from instrumentzero.arena.scoring import validate_evidence
from instrumentzero.arena.simulator import make_case


def test_unloaded_contrasts_and_local_rank():
    case = make_case(49, kind="carryover")
    records = []
    for key in bracket.SCHEDULE:
        records.append(case.read(key, records))
    actions, x = bracket.design(records)
    idx = [i for i, key in enumerate(actions) if key == "zero"]
    assert idx == [0, 2, 7]
    np.testing.assert_allclose(x[idx], [[0, 0], [11 / 60, 0.8], [49 / 60, 0]])
    assert np.all(x[[4, 5]] == 0)
    ideal = case.bias + x[idx] @ np.array([case.drift_mm, case.memory_mm_per_n])
    z0, z11, z49 = ideal
    assert 60 * (z49 - z0) / 49 == pytest.approx(0.2)
    assert (z11 - z0 - (11 / 49) * (z49 - z0)) / 0.8 == pytest.approx(0.18)
    assert bracket.estimate(records)["rank"] == 7
    assert records[-1]["end_s"] == 54


@pytest.mark.parametrize("kind", ["standard", "rattle", "carryover"])
def test_bracket_never_touches_a_future_observation(kind):
    case = make_case(42, kind=kind)
    records = []
    while True:
        choices = available(records, case.gauges)
        action = bracket.decide(records, choices)
        if isinstance(action, dict):
            validate_evidence(action, records)
            break
        assert action in choices
        records.append(case.read(action, records))
    assert [r["action"] for r in records[:8]] == list(bracket.SCHEDULE)
    assert records[-1]["end_s"] <= BUDGET
    result = bracket.estimate(records)
    assert json.loads(json.dumps(result, allow_nan=False)) == result
    assert all(-1e-12 <= x <= 1 + 1e-12 for x in result["probabilities"].values())
    assert 0 <= result["drift_probability"] <= 1 + 1e-12
    assert result["probabilities"]["sensor"] >= result["drift_probability"] - 1e-12


def test_unevaluable_rig_and_time_advancing_without_a_reading():
    decision = bracket.decide([], available([], False))
    assert decision["diagnosis"] == "unresolved" and decision["stiffness_n_m"] is None
    case = make_case(42)
    records = []
    for a in ("high", "revise", "zero"):
        records.append(case.read(a, records))
    actions, x = bracket.design(records)
    assert actions == ["high", "zero"]
    np.testing.assert_allclose(x[-1], [10 / 60, 0.8])


def test_paired_follow_up_integrity(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "scripts"))
    study = importlib.import_module("bracket_study")
    out = tmp_path / "study"
    result = study.study(out, "development", 87, 1)
    assert result["policy_runs"] == 97
    assert result == study.verify(out)
    assert result["domains"]["dynamic"]["bracket"]["n"] == 6
    assert result["bracket_minus_dynamic"]["contrast"]["apparatuses"] == 1
    assert result["domains"]["static"]["bracket"]["n"] == 2
    a = list(study.variants("final", 81, 1))
    assert len(a) == 35
    assert len({c.seed for *_, c in a}) == 14
    for row in study.original.load_rows(out):
        assert row["outcomes"]["bracket"]["steps"] == row["outcomes"]["static_refit"]["steps"]


def test_only_machine_roundoff_may_be_clamped():
    assert bracket._probability(np.nextafter(1.0, 2.0)) == 1.0
    assert bracket._probability(0.123) == 0.123
    for invalid in [1.0000001, -0.000001, float("nan")]:
        with pytest.raises(ArithmeticError):
            bracket._probability(invalid)
