"""Integrity of paired simulation studies. No final answer data in CI fixtures."""

import importlib.util
from collections import Counter, defaultdict
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location(
    "arena_study", Path(__file__).parents[1] / "scripts/arena_study.py"
)
study = importlib.util.module_from_spec(spec)
spec.loader.exec_module(study)


def test_development_round_trip(tmp_path):
    out = tmp_path / "example"
    initial = study.write_study(out, "development", 37, 1)
    assert initial["policy_runs"] == 48
    assert study.verify(out, rerun=True) == initial
    with pytest.raises(FileExistsError):
        study.write_study(out, "development", 37, 1)
    (out / "results.json").write_bytes(b"{}")
    with pytest.raises(ValueError, match="checksum"):
        study.verify(out)


def test_independent_seeds_and_matched_stresses():
    dev = {case.seed for _, _, _, case in study.cases("development", 123, 2)}
    groups = defaultdict(set)
    for block, name, i, case in study.cases("final", 123, 2):
        assert case.seed not in dev
        groups[case.seed].add(block)
    assert Counter(map(len, groups.values())) == {1: 34, 2: 8, 8: 6}
    assert set(study.REORDERED) == {"zero", "high", "mid", "mount", "reference", "low", "calibrate", "revise"}


def test_pair_test_keeps_sign_and_ties():
    result = study.compare({"x": [0] * 3, "y": [1] * 6})
    assert result["p_two_sided"] == pytest.approx(2 / 64)
    assert result["wins"] == 6 and result["losses"] == 0 and result["ties"] == 3
    assert study.compare({"ties": [0] * 8})["p_two_sided"] == 1
