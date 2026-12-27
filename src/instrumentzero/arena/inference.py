"""Conditional inference with explicit rank and lack-of-fit checks.

Compare all sixteen combinations. Calibration is a shared latent gain/zero.
The Laplace weights are approximate because gain multiplies displacement.
"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import product

import numpy as np
from scipy.special import gammaincc, ndtr, softmax

from .protocol import LABELS, MENU, OPTICAL, label

# Optical offset [mm], tangent compliance [mm/N], base compliance [mm/N],
# quadratic response [mm/N²], dimensionless gain.
NOMINAL = np.array([0.0, 12.5, 1.0, 0.0, 1.0])
FLAGS = np.array(list(product([False, True], repeat=4)))
NAMES = tuple(map(label, FLAGS))
_BROAD = FLAGS[:, [1, 0, 2, 3, 1]]
SD = np.where(_BROAD, [0.22, 2.2, 1.7, 2.8, 0.085], [0.012, 0.045, 0.024, 0.025, 0.0015])
LOG_PRIOR = np.log(np.where(FLAGS, 0.32, 0.68)).sum(axis=1)
# Coefficients for b, gC, gM, gQ, g, C, M, Q respectively.
_ROWS = {}
for _a, _s in MENU.items():
    _f = _s.force_n or 0.0
    if _a in OPTICAL:
        _ROWS[_a] = (1, _f, _f, _f**2, 0, 0, 0, 0)
    elif _a == "calibrate":
        _ROWS[_a] = (1, 0, 0, 0, 10, 0, 0, 0)
    elif _a == "reference":
        _ROWS[_a] = (0, 0, 0, 0, 0, _f, 0, _f**2)
    elif _a == "mount":
        _ROWS[_a] = (0, 0, 0, 0, 0, 0, _f, 0)


def forward(theta, settings):
    """Vectorized response and local Jacobian. No access to the generator."""
    x = np.array([_ROWS[a] for a in settings], dtype=float).reshape((-1, 8))
    u = theta[:, 1:4] @ x[:, 1:4].T + x[:, 4]
    gain = theta[:, 4:5]
    means = theta[:, :1] * x[:, 0] + gain * u + theta[:, 1:4] @ x[:, 5:].T
    h = np.empty((*means.shape, 5))
    h[:, :, 0] = x[:, 0]
    h[:, :, 1:4] = gain[:, :, None] * x[:, 1:4] + x[:, 5:]
    h[:, :, 4] = u
    return means, h


@dataclass
class Posterior:
    weights: np.ndarray
    centers: np.ndarray
    covariances: np.ndarray
    rank: int
    revised: bool
    bad_fit: bool

    def moments(self):
        mean = self.weights @ self.centers
        delta = self.centers - mean
        covariance = np.einsum("i,ijk->jk", self.weights, self.covariances)
        covariance += (delta.T * self.weights) @ delta
        return mean, covariance

    def interval(self):
        """Central mixture quantiles in compliance, inverted in reverse order."""
        mu = self.centers[:, 1]
        sd = np.sqrt(self.covariances[:, 1, 1])
        low = np.full(3, np.min(mu - 10 * sd))
        high = np.full(3, np.max(mu + 10 * sd))
        # Until a revision is purchased, report the small-curvature bank.
        weights = self.weights if self.revised else self.weights * ~FLAGS[:, 3]
        weights = weights / weights.sum()
        for _ in range(38):
            x = (low + high) / 2
            below = ndtr((x[:, None] - mu) / sd) @ weights < [0.025, 0.5, 0.975]
            low, high = np.where(below, x, low), np.where(below, high, x)
        if low[0] <= 0:
            return None, None
        values = (1000.0 / low).tolist()
        return values[1], [values[2], values[0]]

    def estimate(self):
        probabilities = dict(zip(LABELS, (self.weights @ FLAGS).tolist(), strict=True))
        best = int(self.weights.argmax())
        confidence = float(self.weights[best])
        k, bounds = None, None
        if self.rank < 5:
            reason = f"Only {self.rank} of 5 independent parameter directions measured. Competing explanations remain."
        elif self.bad_fit:
            reason = "The scatter exceeds the model and noise allowance. Check the setup."
        elif not self.revised and probabilities["model"] >= 0.5:
            reason = "Curvature is plausible. Revise the model before interpreting stiffness."
        else:
            k, bounds = self.interval()
            if bounds is None:
                reason = "The compliance interval reaches zero. Stiffness has no finite upper bound."
            elif confidence < 0.65:
                reason = "Several explanations still have appreciable support."
            else:
                return dict(
                    diagnosis=NAMES[best],
                    confidence=confidence,
                    stiffness_n_m=k,
                    interval_n_m=bounds,
                    probabilities=probabilities,
                    reason="Full-rank checks support this combination under the assumed noise model.",
                )
        return dict(
            diagnosis="unresolved",
            confidence=0.0,
            stiffness_n_m=k,
            interval_n_m=bounds,
            probabilities=probabilities,
            reason=reason,
        )


def infer(records):
    observations = [r for r in records if r["action"] != "revise"]
    revised = len(records) != len(observations)
    actions = [r["action"] for r in observations]
    y = np.array([r["value_mm"] for r in observations])
    noise = np.array([r["sigma_mm"] for r in observations])
    centers = np.broadcast_to(NOMINAL, SD.shape)
    if not actions:
        return Posterior(
            softmax(LOG_PRIOR), centers, np.array([np.diag(s * s) for s in SD]), 0, revised, False
        )

    # Reuse the original prior at every linearization. No observation is counted twice.
    for _ in range(5):
        mean, h = forward(centers, actions)
        z = (y - mean + np.einsum("ijk,ik->ij", h, centers - NOMINAL)) / noise
        design = h * SD[:, None, :] / noise[None, :, None]
        transpose = design.swapaxes(1, 2)
        precision = np.eye(5) + transpose @ design
        v = np.linalg.inv(precision)
        u = np.einsum("ijk,ik->ij", v @ transpose, z)
        centers = NOMINAL + SD * u
    cov = SD[:, :, None] * v * SD[:, None, :]
    predictions, jacobian = forward(centers, actions)
    rss = np.sum(((predictions - y) / noise) ** 2, axis=1)
    log_det = np.linalg.slogdet(precision)[1]
    weights = softmax(LOG_PRIOR - 0.5 * (rss + np.sum(u * u, axis=1) + log_det))
    rank = int(np.linalg.matrix_rank(jacobian[-1]))
    # This is a lack-of-fit guard. Adaptive designs and penalization preclude
    # an exact chi-squared significance interpretation.
    dof = len(actions) - rank
    bad_fit = dof > 0 and gammaincc(dof / 2, rss[-1] / 2) < 0.001
    return Posterior(weights, centers, cov, rank, revised, bool(bad_fit))
