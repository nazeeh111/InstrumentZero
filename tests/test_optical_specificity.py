"""Independent toggles must produce matched negatives as well as positives."""

import importlib
import json
from dataclasses import replace
from pathlib import Path

import pytest

from instrumentzero.arena import bracket
from instrumentzero.arena.protocol import LABELS, available
from instrumentzero.arena.scenarios import BACKGROUNDS, VARIANTS, factorial_case, scenario


@pytest.fixture
def runner(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "scripts"))
    return importlib.import_module("optical_specificity")


def test_orthogonal_factors_and_noise():
    for background in BACKGROUNDS:
        cases = [factorial_case(83, "final", background, v) for v in VARIANTS]
        assert len({(c.compliance, c.mount, c.quadratic) for c in cases}) == 1
        assert len({c.read("mount", [])["value_mm"] for c in cases}) == 1
        assert len({c.read("reference", [])["value_mm"] for c in cases}) == 1
        assert len({c.read("zero", [])["value_mm"] for c in cases}) == 2
        for case, (static, drift, memory) in zip(cases, VARIANTS, strict=True):
            assert ("sensor" in case.condition) == (static or drift or memory)
            assert bool(case.drift_mm) == drift
            assert bool(case.memory_mm_per_n) == memory
            assert all((k in case.condition) == (k in background) for k in LABELS if k != "sensor")


def test_noiseless_unloaded_estimates(runner):
    for effects in VARIANTS:
        case = factorial_case(12, "final", "specimen+mount+model", effects)
        records = []
        for action in bracket.SCHEDULE:
            reading = case.read(action, records)
            if action == "zero":
                prev = records[-1]["force_n"] or 0 if records else 0
                reading["value_mm"] = (
                    case.bias
                    + (reading["end_s"] - reading["cost_s"]) * case.drift_mm / 60
                    + case.memory_mm_per_n * prev
                )
            records.append(reading)
        controls = runner.zero_contrasts(records)
        assert controls["drift"] == pytest.approx(case.drift_mm)
        assert controls["memory"] == pytest.approx(case.memory_mm_per_n)
        other = replace(case, compliance=10.0)
        assert other.read("zero", []) == case.read("zero", [])


def test_balanced_groups_negative_control_and_replay(tmp_path, runner):
    output = tmp_path / "specificity"
    result = runner.study(output, 26304, 1)
    assert result == runner.verify(output)
    assert result["n"] == 64 and result["independent_apparatuses"] == 8
    rows = list(runner.first.load_rows(output))
    assert len({r["hidden"]["seed"] for r in rows}) == 8
    for row in rows:
        row["probability"] = {"drift": 1.0, "memory": 1.0}
    baseline = runner.analyze(rows)["methods"]["bracket"]
    for k in ("drift", "memory"):
        assert baseline[k]["balanced_accuracy"]["value"] == 0.5
        assert baseline[k]["tp"] == baseline[k]["fp"] == 32
    assert baseline["joint_accuracy"]["value"] == 0.25
    with pytest.raises(ValueError):
        runner.analyze(rows[:-1])
    (output / "results.json").write_text(json.dumps({}))
    with pytest.raises(ValueError, match="Changed"):
        runner.verify(output)


def test_mixed_sandbox_keeps_twin_and_joint_cases():
    states = [scenario(i, "final", "mixed") for i in range(160)]
    assert any(not c.gauges for c in states)
    assert any(c.condition == "specimen+sensor+mount+model" for c in states)
    for c in states:
        if not c.gauges:
            assert "reference" not in available([], c.gauges)
