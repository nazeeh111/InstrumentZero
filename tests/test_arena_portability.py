from __future__ import annotations

import json
import math
from copy import deepcopy
from pathlib import Path

import pytest

from instrumentzero.arena.service import verify_receipt


def closed():
    return json.loads((Path(__file__).parents[1] / "examples/arena/closed-trial.json").read_bytes())


def test_replay_across_math_libraries_keeps_the_original_trial():
    trial = closed()
    expected = verify_receipt(trial)
    assert expected["score"] == 98.527452 and expected["diagnosis"] == "sensor+mount+model"
    for reading in (trial["jobs"][0]["record"], trial["trial"]["records"][0]):
        reading["raw_mm"][0] = math.nextafter(reading["raw_mm"][0], math.inf)
    gauge = trial["trial"]["result"]["reference"]
    gauge["raw_mm"][0][0] = math.nextafter(gauge["raw_mm"][0][0], -math.inf)
    gauge["stiffness_n_m"] = math.nextafter(gauge["stiffness_n_m"], math.inf)
    original = deepcopy(trial)
    assert verify_receipt(trial) == expected
    assert trial == original


@pytest.mark.parametrize("change", ["copy", "sample", "boolean", "setting", "reference", "derived", "score"])
def test_tolerance_is_limited_to_roundoff_in_regenerated_readings(change):
    audit = closed()
    job_readout = audit["jobs"][0]["record"]
    saved = audit["trial"]["records"][0]
    result = audit["trial"]["result"]
    if change == "copy":
        job_readout["raw_mm"][0] = math.nextafter(job_readout["raw_mm"][0], math.inf)
    elif change == "sample":
        for reading in (job_readout, saved):
            reading["raw_mm"][0] += 1e-9
    elif change == "boolean":
        job_readout["force_n"] = saved["force_n"] = False
    elif change == "setting":
        job_readout["force_n"] = saved["force_n"] = 1e-15
    elif change == "reference":
        result["reference"]["raw_mm"][1][2] += 1e-9
    elif change == "derived":
        result["reference"]["stiffness_n_m"] += 1e-7
    else:
        result["score"] = math.nextafter(result["score"], math.inf)
    with pytest.raises(ValueError):
        verify_receipt(audit)
