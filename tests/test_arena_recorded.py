"""Force labels, time alignment and provenance must survive a chronological split."""

import hashlib
import json
import shutil
from pathlib import Path

import numpy as np
import pytest

from instrumentzero.arena import recorded

DATA = Path(__file__).resolve().parents[1] / "data"
SOURCE = DATA / "nickel-sensor"


def test_native_channels_and_archive_predictions():
    t, force, drops = recorded._read(DATA)
    assert t[7] == pytest.approx(0.799)  # 20:12:36:30 means 30 milliseconds
    assert force[50] == pytest.approx(0.229)
    assert drops[1] == pytest.approx((0x83BA5D - 0x83BC25) * 4.096 / 0x800000)
    result = recorded.replay(DATA)
    assert result["live_hardware_run"] is False
    assert result["source_kind"] == "recorded replay"
    assert json.loads(json.dumps(result, allow_nan=False)) == result
    assert result["provenance"]["sha256"] == {
        entry["file"]: entry["sha256"]
        for entry in json.loads((SOURCE / "source-files.json").read_bytes())
        if entry["file"] in {"capacitance_AD7746_raw_codes.txt", "force_reference_raw.csv"}
    }
    cal = result["calibration"]
    assert cal["force_landmarks_s"] == [4.208, 23.962]
    assert cal["capacitance_landmarks_index"] == [26, 153]
    assert cal["paired_count"] == 238
    assert cal["training_rmse_n"] == pytest.approx(0.0572397020125)
    assert result["screen_limit_n"] == pytest.approx(3 * cal["training_rmse_n"])

    # Reconstruct the frozen affine fit by a separate least-squares path.
    seconds = 4.208 + (np.arange(459) - 26) * (23.962 - 4.208) / 127
    x = np.interp(t, seconds, drops)
    matrix = np.column_stack([np.ones(len(x)), x])
    beta = np.linalg.lstsq(matrix[2:240], force[2:240], rcond=None)[0]
    trial = result["recorded"]
    np.testing.assert_allclose(trial["predicted_n"], matrix[320:420] @ beta, atol=1e-12, rtol=0)
    np.testing.assert_array_equal(trial["reference_n"], force[320:420])
    assert trial["rmse_n"] == pytest.approx(0.236069663359)
    assert trial["count"] == 100
    assert trial["discrepancy_flag"] is True
    assert trial["diagnosis"] == "unresolved"


def test_only_force_prefix_can_affect_model_and_predictions():
    t, force, drops = recorded._read(DATA)
    baseline = recorded._trial(t, force, drops)
    changed = force.copy()
    changed[240:320] += 7.0
    changed[420:] -= 11.0
    assert recorded._trial(t, changed, drops) == baseline
    changed[320:420] = baseline["recorded"]["predicted_n"]
    replay = recorded._trial(t, changed, drops)
    assert replay["calibration"] == baseline["calibration"]
    assert replay["screen_limit_n"] == baseline["screen_limit_n"]
    assert replay["recorded"]["predicted_n"] == baseline["recorded"]["predicted_n"]
    assert replay["recorded"]["rmse_n"] == 0.0
    assert replay["recorded"]["discrepancy_flag"] is False
    assert replay["recorded"]["diagnosis"] == "unresolved"

    changed_drops = drops.copy()
    changed_drops[180:] += 0.01
    replay = recorded._trial(t, force, changed_drops)
    assert replay["calibration"] == baseline["calibration"]
    assert replay["recorded"]["predicted_n"] != baseline["recorded"]["predicted_n"]


def test_timing_sensitivity_and_injected_faults_are_distinct_from_recorded():
    t, force, drops = recorded._read(DATA)
    originals = [x.copy() for x in (t, force, drops)]
    result = recorded._trial(t, force, drops)
    for current, original in zip((t, force, drops), originals, strict=True):
        np.testing.assert_array_equal(current, original)
    early, late = result["timing_sensitivity"]
    assert [early["test_clock_shift_s"], late["test_clock_shift_s"]] == [-1, 1]
    assert early["rmse_n"] == pytest.approx(0.0849595671396)
    assert late["rmse_n"] == pytest.approx(0.399529654111)
    assert early["discrepancy_flag"] is False and late["discrepancy_flag"] is True
    controls = result["injected_data_faults"]
    assert controls["max_residual_difference_n"] < 1e-12
    assert controls["capacitance_copy"]["rmse_n"] == pytest.approx(0.720275178069)
    assert controls["reference_copy"]["force_offset_n"] == pytest.approx(-0.487274245994)
    for branch in (early, late, controls["capacitance_copy"], controls["reference_copy"]):
        assert branch["diagnosis"] == "unresolved"


@pytest.mark.parametrize("name", ["force_reference_raw.csv", "capacitance_AD7746_raw_codes.txt"])
def test_missing_and_truncated_sources_cannot_be_silently_substituted(tmp_path, name):
    target = tmp_path / "nickel-sensor"
    target.mkdir()
    for channel in ("force_reference_raw.csv", "capacitance_AD7746_raw_codes.txt"):
        if channel != name:
            shutil.copyfile(SOURCE / channel, target / channel)
    with pytest.raises(ValueError, match="Missing nickel-sensor"):
        recorded.replay(tmp_path)
    raw = (SOURCE / name).read_bytes()
    # A mutable local manifest cannot make a damaged archive eligible.
    (target / name).write_bytes(raw[:-1])
    (target / "source-files.json").write_text(
        json.dumps([{"file": name, "sha256": hashlib.sha256(raw[:-1]).hexdigest()}])
    )
    with pytest.raises(ValueError, match="SHA-256"):
        recorded.replay(tmp_path)


def test_short_or_flat_prefix_and_extrapolated_alignment_are_rejected():
    t, force, drops = recorded._read(DATA)
    with pytest.raises(ValueError, match="596 force"):
        recorded._trial(t, force[:-1], drops)
    with pytest.raises(ValueError, match="prefixes"):
        recorded._calibrate(t[:240], force[:240], drops[:179])
    with pytest.raises(ValueError, match="positive loading ramp"):
        recorded._calibrate(t[:240], force[:240], np.zeros(180))
    cal = recorded._calibrate(t[:240], force[:240], drops[:180])
    with pytest.raises(ValueError, match="support"):
        recorded._predict(cal, t[320:420], drops[180:200])
    with pytest.raises(ValueError, match="support"):
        recorded._predict(cal, t[:100], drops[180:])
