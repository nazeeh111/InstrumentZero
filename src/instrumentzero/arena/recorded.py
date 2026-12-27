"""A retrospective, label-blind check on two real, unsynchronized recordings.

Dera, Konopacka and Jarząbek, Mendeley Data v1, doi:10.17632/syjkdyzmxj.1
(CC BY 4.0). See docs/arena/RECORDED.md. No physical intervention or live data.
"""

from __future__ import annotations

import csv
import hashlib
from pathlib import Path

import numpy as np

_FORCE = "force_reference_raw.csv"
_CAP = "capacitance_AD7746_raw_codes.txt"
_SHA256 = {
    _FORCE: "a78213fbc705cc50600e70221591edca1a4fc5d6e49f38a79d7f392664779a2a",
    _CAP: "4d797cba5deb1bebefb755f886beda9f4931c51e3cbb70ce4e0b7e3a8d383e60",
}
# Zero-based, half-open. The eighty intervening force records are never fitted or scored.
_TRAIN_FORCE, _TRAIN_CAP = 240, 180
_TEST = slice(320, 420)


def _milliseconds(stamp: str) -> int:
    # The logger writes :30 for 30 ms, not three tenths of a second.
    hour, minute, second, ms = map(int, stamp.split(":"))
    return ((hour * 60 + minute) * 60 + second) * 1000 + ms


def _read(data_dir: Path) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    files = {}
    for name, expected in _SHA256.items():
        path = Path(data_dir) / "nickel-sensor" / name
        if not path.is_file():
            raise ValueError(f"Missing nickel-sensor/{name}. Use --data-dir pointing to the checkout's data.")
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != expected:
            raise ValueError(f"{name} differs from the pinned Dera et al. v1 SHA-256")
        files[name] = raw.decode("ascii").splitlines()

    rows = list(csv.DictReader(files[_FORCE], delimiter=";"))
    ms = np.array([_milliseconds(row["Time"]) for row in rows])
    force = np.array([float(row["Canal 1"].replace(",", ".")) for row in rows])
    # Eq. 5. Taking the signed drop cancels the midscale offset.
    codes = np.array([int(row.split()[0], 16) for row in files[_CAP][14:]])
    if len(force) != 596 or len(codes) != 459 or not np.all(np.diff(ms) > 0):
        raise ValueError("Unexpected Figure 7 channel lengths or time order")
    return (ms - ms[0]) / 1000, force - force[0], (codes[0] - codes) * (4.096 / 0x800000)


def _knots(x: np.ndarray, y: np.ndarray) -> tuple[float, float]:
    """Locate two ramp landmarks in one prefix, without the other channel.

    Fit an offset and a positive scale on a clipped ramp for every admissible
    pair of sample knots. Minimize squared error by maximizing explained sum
    of squares. Retain at least ten observations at each end and in the ramp.
    """
    # Each ramp is the difference between two capped copies of x. Compute
    # their moments once, avoiding a full trace per pair of knots. Where
    # the ramp is nonzero, the lower cap equals x[start].
    capped = np.minimum.outer(x, x).astype(float)
    total = capped.sum(axis=1)
    squared = np.square(capped).sum(axis=1)
    mixed = np.einsum("ij,j->i", capped, y - y.mean())
    start, stop = np.triu_indices(len(x) - 18, 10)
    start, stop = start + 9, stop + 9
    sums = total[stop] - total[start]
    scatter = squared[stop] - squared[start] - 2 * x[start] * sums - sums**2 / len(x)
    explained = np.maximum(0, mixed[stop] - mixed[start]) ** 2 / scatter
    if not len(explained) or explained.max() <= 0 or np.ptp(y) == 0:
        raise ValueError("No positive loading ramp for clock alignment")
    best = int(explained.argmax())
    return float(x[start[best]]), float(x[stop[best]])


def _calibrate(t: np.ndarray, f: np.ndarray, c: np.ndarray) -> dict:
    """Fit clock and force only on the two development prefixes."""
    if (len(t), len(f), len(c)) != (_TRAIN_FORCE, _TRAIN_FORCE, _TRAIN_CAP):
        raise ValueError("Calibration requires exactly the two development prefixes")
    t0, t1 = _knots(t, f)
    i0, i1 = _knots(np.arange(len(c)), c)
    period = (t1 - t0) / (i1 - i0)
    origin = t0 - period * i0
    # Restrict to overlap and do not extend endpoint samples.
    clock = origin + period * np.arange(len(c))
    overlap = (t >= clock[0]) & (t <= clock[-1])
    x, y = np.interp(t[overlap], clock, c), f[overlap]
    dx = x - x.mean()
    slope = float((dx @ (y - y.mean())) / (dx @ dx))
    offset = float(y.mean() - slope * x.mean())
    return {
        "force_landmarks_s": [t0, t1],
        "capacitance_landmarks_index": [int(i0), int(i1)],
        "origin_s": origin,
        "seconds_per_code": period,
        "paired_count": len(y),
        "slope_n_per_pf": slope,
        "offset_n": offset,
        "training_rmse_n": float(np.sqrt(np.mean((offset + slope * x - y) ** 2))),
    }


def _predict(cal: dict, times: np.ndarray, drops: np.ndarray, shift_s: float = 0.0) -> np.ndarray:
    """Only timestamps and unlabelled test capacitances enter after calibration."""
    index = (times - cal["origin_s"] - shift_s) / cal["seconds_per_code"]
    grid = _TRAIN_CAP + np.arange(len(drops))
    if not len(grid) or index.min() < grid[0] or index.max() > grid[-1]:
        raise ValueError("Test clock left unseen capacitance support")
    return cal["offset_n"] + cal["slope_n_per_pf"] * np.interp(index, grid, drops)


def _score(predicted: np.ndarray, reference: np.ndarray, limit: float) -> dict:
    error = predicted - reference
    rmse = float(np.sqrt(np.mean(error**2)))
    return {
        "rmse_n": rmse,
        "mean_signed_error_n": float(np.mean(error)),
        "mae_n": float(np.mean(np.abs(error))),
        "discrepancy_flag": rmse > limit,
        "diagnosis": "unresolved",
    }


def _trial(times: np.ndarray, force: np.ndarray, drops: np.ndarray) -> dict:
    if (len(times), len(force), len(drops)) != (596, 596, 459):
        raise ValueError("Figure 7 replay requires 596 force timestamps and values and 459 AD7746 codes")
    cal = _calibrate(times[:_TRAIN_FORCE], force[:_TRAIN_FORCE], drops[:_TRAIN_CAP])
    # A descriptive screen, without an assumed error distribution or coverage level.
    limit = 3 * cal["training_rmse_n"]
    observed = drops[_TRAIN_CAP:]
    predictions = {shift: _predict(cal, times[_TEST], observed, shift) for shift in (0.0, -1.0, 1.0)}
    predicted = predictions[0.0]
    # Two faults on separate copies. Equal changes to the residual can arise
    # on either side of the comparison. Neither modifies the archived series.
    delta_pf = 0.05
    shifted = _predict(cal, times[_TEST], observed + delta_pf)
    delta_n = -cal["slope_n_per_pf"] * delta_pf

    # Reveal held-out reference magnitudes only after every prediction is fixed.
    reference = force[_TEST]
    return {
        "split": {
            "force_train_stop": _TRAIN_FORCE,
            "capacitance_train_stop": _TRAIN_CAP,
            "force_test_start": _TEST.start,
            "force_test_stop": _TEST.stop,
        },
        "calibration": cal,
        "screen_limit_n": limit,
        "recorded": {
            **_score(predicted, reference, limit),
            "count": len(reference),
            "predicted_n": predicted.tolist(),
            "reference_n": reference.tolist(),
        },
        "timing_sensitivity": [
            {"test_clock_shift_s": dt, **_score(predictions[dt], reference, limit)} for dt in (-1.0, 1.0)
        ],
        "injected_data_faults": {
            "capacitance_copy": {
                "drop_offset_pf": delta_pf,
                **_score(shifted, reference, limit),
            },
            "reference_copy": {
                "force_offset_n": delta_n,
                **_score(predicted, reference + delta_n, limit),
            },
            "max_residual_difference_n": float(
                np.max(np.abs((shifted - reference) - (predicted - (reference + delta_n))))
            ),
        },
    }


def replay(data_dir: Path) -> dict:
    """Reproduce the raw comparison, integrity checks and separate injected controls."""
    return {
        "source_kind": "recorded replay",
        "live_hardware_run": False,
        "provenance": {
            "source": "Dera, Konopacka and Jarząbek, Mendeley Data v1, Fig. 7",
            "doi": "10.17632/syjkdyzmxj.1",
            "license": "CC BY 4.0",
            "reference": "Megatron Elektronik KM1403",
            "sensor": "nickel microsensor via AD7746",
            "sha256": dict(_SHA256),
        },
        **_trial(*_read(data_dir)),
        "limits": [
            "One public recording with held-out force values. No fresh blinded experiment.",
            "Missing sensor timestamps. Pairing assumes an affine clock fitted to the prefixes.",
            "The prefix includes archived loads above 3 N, where the paper reports instability.",
            "Tripling training RMSE defines a screen with no calibrated false-alarm probability.",
            "A residual cannot assign a cause. Injected data faults are software controls only.",
        ],
    }
