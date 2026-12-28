"""Deterministic algebra and measurement-noise checks for the post-study contrast."""

from __future__ import annotations

import importlib
import itertools
import math
from pathlib import Path
from statistics import fmean, pstdev

import pytest


@pytest.fixture
def analysis(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "scripts"))
    return importlib.import_module("history_witness")


def readings(tau, memory, drift, gain=1.0, offset=0.08, spring=10.0, base=0.8):
    """Independent integration using a one-second rectangular force train."""
    start, state = 0, 0
    signal = []
    force = [0, 0.8, 0, 0.4, 0.8, 0.8, 0, 0]
    for index, (amplitude, duration) in enumerate(zip(force, (5, 6, 5, 5, 9, 11, 8, 5), strict=True)):
        optical = (spring + base) * amplitude / 0.8 if index != 6 else 10
        y = offset + gain * optical + drift * start / 60 + memory * state
        signal.append(base if index == 4 else spring if index == 5 else y)
        if tau is None:
            state = amplitude
        else:
            rho = math.exp(-1 / tau)
            for _ in range(duration):
                state = rho * state + amplitude / sum(rho**i for i in range(6))
        start += duration
    return signal


def records(analysis, means):
    return [dict(action=a, raw_mm=[x] * 4) for a, x in zip(analysis.PREFIX, means, strict=True)]


@pytest.mark.parametrize("tau", (2, 4, 8, 12, 18, 30, 36, 120))
@pytest.mark.parametrize("memory", (-0.18, 0.18))
def test_same_three_zeros_and_distinct_gauge_contrast(analysis, tau, memory):
    trend = -0.075
    z, x = analysis.noiseless(tau)
    actual = readings(tau, memory, trend)
    aliased = readings(None, memory * (1 - 11 * x / (49 * 0.8)), trend + 60 * memory * x / 49)
    for i in [0, 2, 7]:
        assert actual[i] == pytest.approx(aliased[i], abs=1e-12)
    assert analysis.witness(records(analysis, aliased)) == pytest.approx(0, abs=1e-12)
    measured = analysis.witness(records(analysis, actual))
    assert measured * memory > 0
    assert measured == pytest.approx(analysis.moments(10.8, 1, memory, z, x)[0], abs=1e-12)


def test_variance_includes_the_shared_zero_noise(analysis):
    # D and D^2 have degree at most two in each independent noise source.
    # Symmetric +/- one SD therefore integrates their expectations exactly.
    values = readings(12, 0.18, 0.0)
    std = (0.04, 0.04, 0.04, 0.04, 0.025, 0.035, 0.03, 0.04)
    contrasts = []
    for signs in itertools.product((-1, 1), repeat=len(values)):
        sample = [x + d * u for x, d, u in zip(values, std, signs, strict=True)]
        contrasts.append(analysis.witness(records(analysis, sample)))
    mean, sd = analysis.moments(10.8, 1, 0.18, *analysis.noiseless(12))
    assert fmean(contrasts) == pytest.approx(mean, abs=1e-12)
    assert pstdev(contrasts) == pytest.approx(sd, abs=1e-12)


def test_witness_requires_the_original_order(analysis):
    with pytest.raises(ValueError):
        analysis.witness(list(reversed(records(analysis, readings(8, 0.18, -0.3)))))
