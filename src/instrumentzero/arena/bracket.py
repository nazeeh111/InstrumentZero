"""Follow-up policy for optical drift and load memory, fitted only to released measurements.

The frozen five-parameter study is unchanged. This extension adds two
regressors specific to the optical path, and a zero before and after loading.
"""

from __future__ import annotations

from collections import Counter
from itertools import product

import numpy as np
from scipy.special import gammaincc, ndtr, softmax

from .inference import FLAGS, LOG_PRIOR, NAMES, NOMINAL, SD, forward
from .protocol import BUDGET, LABELS, MENU, OPTICAL
from .scoring import prediction

# The fourth observation is a second excitation, after an unloaded check.
SCHEDULE = ("zero", "high", "zero", "mid", "mount", "reference", "calibrate", "zero")
_EXTRA = np.tile(list(product((False, True), repeat=2)), (len(FLAGS), 1))
_FLAGS = np.repeat(FLAGS, 4, axis=0)
_FLAGS[:, 1] |= np.any(_EXTRA, axis=1)
_GROUP = _FLAGS @ np.array([8, 4, 2, 1])
_CENTER = np.r_[NOMINAL, 0.0, 0.0]
_SCALE = np.column_stack([np.repeat(SD, 4, axis=0), np.where(_EXTRA, [0.30, 0.25], 0.005)])
_LOG_P = np.repeat(LOG_PRIOR, 4) + np.log(np.where(_EXTRA, 0.25, 0.75)).sum(axis=1)


def design(records):
    """Rows for elapsed fraction and previous load. Gauge readings themselves are unaffected."""
    actions, extra = [], []
    previous = 0.0
    for row in records:
        a = row["action"]
        if a == "revise":
            continue
        actions.append(a)
        elapsed = (row["end_s"] - row["cost_s"]) / BUDGET
        extra.append((elapsed, previous) if a in (*OPTICAL, "calibrate") else (0.0, 0.0))
        previous = MENU[a].force_n or 0.0
    return actions, np.asarray(extra).reshape((-1, 2))


def _response(theta, actions, x):
    base, h = forward(theta[:, :5], actions)
    return base + theta[:, 5:] @ x.T, np.concatenate([h, np.broadcast_to(x, (*base.shape, 2))], axis=2)


def _fit(records):
    measured = [r for r in records if r["action"] != "revise"]
    actions, x = design(records)
    y = np.array([r["value_mm"] for r in measured])
    noise = np.array([r["sigma_mm"] for r in measured])
    theta = np.broadcast_to(_CENTER, _SCALE.shape)
    if not measured:
        return softmax(_LOG_P), theta, np.array([np.diag(s * s) for s in _SCALE]), 0, False
    for _ in range(5):
        response, h = _response(theta, actions, x)
        z = (y - response + np.einsum("ijk,ik->ij", h, theta - _CENTER)) / noise
        a = h * _SCALE[:, None, :] / noise[None, :, None]
        precision = np.eye(7) + a.swapaxes(1, 2) @ a
        inv = np.linalg.inv(precision)
        beta = np.einsum("ijk,ik->ij", inv @ a.swapaxes(1, 2), z)
        theta = _CENTER + _SCALE * beta
    cov = _SCALE[:, :, None] * inv * _SCALE[:, None, :]
    predicted, jacobian = _response(theta, actions, x)
    rss = np.sum(((predicted - y) / noise) ** 2, axis=1)
    rank = int(np.linalg.matrix_rank(jacobian[-1]))
    dof = len(actions) - rank
    rejected = bool(dof > 0 and gammaincc(dof / 2, rss[-1] / 2) < 0.001)
    mass = softmax(_LOG_P - 0.5 * (rss + np.sum(beta**2, axis=1) + np.linalg.slogdet(precision)[1]))
    return mass, theta, cov, rank, rejected


def _interval(mass, theta, cov):
    mu, sd = theta[:, 1], np.sqrt(cov[:, 1, 1])
    lo, hi = np.full(3, np.min(mu - 10 * sd)), np.full(3, np.max(mu + 10 * sd))
    for _ in range(38):
        mid = (lo + hi) / 2
        lower = ndtr((mid[:, None] - mu) / sd) @ mass < [0.025, 0.5, 0.975]
        lo, hi = np.where(lower, mid, lo), np.where(lower, hi, mid)
    if lo[0] <= 0:
        return None, None
    values = (1000 / lo).tolist()
    return values[1], [values[2], values[0]]


def _probability(value):
    # Summing posterior components can exceed one by a unit of roundoff.
    # A larger discrepancy is a numerical failure, never an admissible score.
    if not -1e-12 <= value <= 1 + 1e-12:
        raise ArithmeticError("Invalid posterior mass")
    return max(0.0, min(1.0, float(value)))


def estimate(records, fit=None):
    mass, theta, cov, rank, bad = _fit(records) if fit is None else fit
    revised = any(r["action"] == "revise" for r in records)
    probabilities = dict(zip(LABELS, map(_probability, mass @ _FLAGS), strict=True))
    # Several hidden patterns of drift, memory and scale lead to the same
    # public sensor label. Sum them before deciding whether to abstain.
    group_mass = np.bincount(_GROUP, weights=mass, minlength=16)
    best = int(group_mass.argmax())
    result = dict(
        diagnosis="unresolved",
        confidence=0.0,
        probabilities=probabilities,
        stiffness_n_m=None,
        interval_n_m=None,
        rank=rank,
        residual_rejection=bad,
        drift_probability=_probability(mass @ _EXTRA[:, 0]),
        memory_probability=_probability(mass @ _EXTRA[:, 1]),
    )
    if rank < 7:
        result["reason"] = f"{rank} of 7 directions measured. Bracket the load with independent checks."
    elif bad:
        result["reason"] = "The drift and previous-load model still leaves excess residuals."
    elif not revised and probabilities["model"] >= 0.5:
        result["reason"] = "A curved response needs a model revision before estimating the spring."
    else:
        w = mass if revised else mass * (~_FLAGS[:, 3])
        k, bounds = _interval(w / w.sum(), theta, cov)
        if k is None:
            result["reason"] = "A compliance interval reaching zero cannot bound the stiffness."
        else:
            result.update(stiffness_n_m=k, interval_n_m=bounds)
            if group_mass[best] < 0.65:
                result["reason"] = "Time, load history and static changes remain hard to separate."
            else:
                result.update(
                    diagnosis=NAMES[best],
                    confidence=_probability(group_mass[best]),
                    reason="The model accounts for elapsed time and the preceding load.",
                )
    return result


def choose(records, choices, fit=None):
    if not choices:
        return None, "Budget exhausted."
    seen = Counter(r["action"] for r in records)
    if not any(a in choices or seen[a] for a in ("mount", "reference")):
        return None, "The offered channels cannot separate spring and mount."
    for a in SCHEDULE:
        if seen[a]:
            seen[a] -= 1
        elif a in choices:
            if a == "zero":
                return a, "Compare unloaded readings before and after a load, and again late in the trial."
            return a, MENU[a].description
    mass, theta, cov, rank, bad = _fit(records) if fit is None else fit
    if "revise" in choices and mass @ _FLAGS[:, 3] > 0.25:
        return "revise", "Retain the curved-response components when estimating stiffness."
    candidates = [a for a in choices if a != "revise"]
    if not candidates or bad:
        return None, "Stop and review the recorded evidence."
    # Spend a remaining slot on an adaptive repeat. Maximize the sum of
    # fractional variance reductions for compliance, drift and memory.
    mean = mass @ theta
    delta = theta - mean
    variance = np.einsum("i,ijk->jk", mass, cov) + (delta.T * mass) @ delta
    spent = records[-1]["end_s"] if records else 0

    def utility(a):
        fake = dict(action=a, end_s=spent + MENU[a].cost_s, cost_s=MENU[a].cost_s)
        acts, x = design([*records, fake])
        h = _response(mean[None, :], acts[-1:], x[-1:])[1][0, 0]
        cross = variance @ h
        reductions = cross**2 / ((MENU[a].sigma_mm ** 2 + h @ cross) * variance.diagonal())
        return float(reductions[[1, 5, 6]].sum()) / MENU[a].cost_s

    return max(
        candidates, key=utility
    ), "Repeat the check with the largest predicted gain for stiffness and history."


def decide(records, choices):
    action, _ = choose(records, choices)
    return action or prediction(estimate(records))
