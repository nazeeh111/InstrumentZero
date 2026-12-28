"""Participant-side response functions. No access to hidden case definitions."""

from __future__ import annotations

import math

import numpy as np

from .inference import NOMINAL, forward
from .protocol import BUDGET, MENU, OPTICAL

# The first model is the original, one-previous-load assumption.
TIMES = (0.0, 4.0, 8.0, 18.0, 36.0)


def exposures(records, times=TIMES):
    """Time and residual load at each readout, using only the public clock.

    Integrate forward over held loads. A revision or unobserved gap counts
    as unloading for the continuous models. The first model keeps the last
    measured force, including across a revision, as in the earlier policy.
    """
    observed = [r for r in records if r["action"] != "revise"]
    rows = np.zeros((len(times), len(observed), 2))
    for i, tau in enumerate(times):
        state, end = 0.0, 0
        for j, r in enumerate(observed):
            start = r["end_s"] - r["cost_s"]
            if start < end:
                raise ValueError("Non-monotonic measurement clock.")
            if tau:
                state *= math.exp(-(start - end) / tau)
            if r["action"] in (*OPTICAL, "calibrate"):
                rows[i, j] = start / BUDGET, state
            force = MENU[r["action"]].force_n or 0.0
            end = r["end_s"]
            if not tau:
                state = force
            else:
                change = -math.expm1(-r["cost_s"] / tau)
                state += change * (force / -math.expm1(-6 / tau) - state)
    return rows


def schedule_rows(actions):
    end = 0
    rows = []
    for name in actions:
        cost = MENU[name].cost_s
        end += cost
        rows.append(dict(action=name, cost_s=cost, end_s=end))
    return rows


def information(order):
    """Per-kernel local information for drift and memory after projecting out the static law."""
    noise = np.array([MENU[a].sigma_mm for a in order])
    static = forward(NOMINAL[None, :], order)[1][0] / noise[:, None]
    q = np.linalg.qr(static, mode="reduced")[0]
    extra = exposures(schedule_rows(order)) / noise[:, None]
    residual = extra - q @ (q.T @ extra)
    return residual.swapaxes(-1, -2) @ residual
