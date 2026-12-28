"""Joint optical history fit with a small discrete prior over response times.

Keep one posterior per response time until scoring a decision. A reading
only enters once. The extra time constants are nuisance hypotheses, not
separate observations, faults or independently calibrated parameters.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

import numpy as np
from scipy.special import gammaincc, softmax

from . import bracket
from .inference import NAMES, forward
from .kernel import TIMES, exposures
from .protocol import LABELS, MENU
from .scoring import prediction

# Worst-direction design over the five assumed kernels, see scripts/design_order.py.
ORDER = ("zero", "mount", "reference", "calibrate", "mid", "zero", "zero", "high")


def _response(theta, actions, extra):
    mean, jac = forward(theta[:, :5], actions)
    return mean + np.einsum("ik,ink->in", theta[:, 5:], extra), np.concatenate([jac, extra], axis=2)


@dataclass(frozen=True)
class Fit:
    times: tuple
    mass: np.ndarray
    centers: np.ndarray
    cov: np.ndarray
    rank: int
    bad: bool

    def _utility(self, records, action):
        """Fractional reductions in C,d,h from one linear update of the mixture moments."""
        end = records[-1]["end_s"] if records else 0
        cost = MENU[action].cost_s
        planned = dict(action=action, end_s=end + cost, cost_s=cost)
        x = exposures([*records, planned], self.times)[:, -1:]
        mean, jac = _response(self.centers, [action], np.repeat(x, len(bracket._GROUP), axis=0))
        w = self.mass
        projections = jac[:, 0]
        delta = self.centers - w @ self.centers
        offset = mean[:, 0] - w @ mean[:, 0]
        cross = np.einsum("ijk,ik->ij", self.cov, projections)
        variance = w @ (self.cov.diagonal(axis1=1, axis2=2) + delta**2)
        marginal = MENU[action].sigma_mm ** 2 + w @ (np.sum(cross * projections, axis=1) + offset**2)
        reductions = (w @ (cross + delta * offset[:, None])) ** 2 / (marginal * variance)
        return float(reductions[[1, 5, 6]].sum()) / cost

    def estimate(self, records):
        flags = self.mass.reshape(len(self.times), -1).sum(axis=0)
        support = np.bincount(bracket._GROUP, weights=flags, minlength=16)
        best = int(np.argmax(support))
        probs = dict(zip(LABELS, map(bracket._probability, flags @ bracket._FLAGS), strict=True))
        answer = dict(
            diagnosis="unresolved",
            confidence=0.0,
            probabilities=probs,
            stiffness_n_m=None,
            interval_n_m=None,
            rank=self.rank,
            residual_rejection=self.bad,
            drift_probability=bracket._probability(flags @ bracket._EXTRA[:, 0]),
            memory_probability=bracket._probability(flags @ bracket._EXTRA[:, 1]),
        )
        revised = any(r["action"] == "revise" for r in records)
        if self.rank < 7:
            answer["reason"] = f"Only {self.rank} of 7 directions measured for at least one history law."
        elif self.bad:
            answer["reason"] = "Every tested history law leaves excess residuals."
        elif not revised and probs["model"] >= 0.5:
            answer["reason"] = "Revise the curved response before interpreting stiffness."
        else:
            w = self.mass if revised else self.mass * np.tile(~bracket._FLAGS[:, 3], len(self.times))
            k, interval = bracket._interval(w / w.sum(), self.centers, self.cov)
            answer.update(stiffness_n_m=k, interval_n_m=interval)
            if k is None:
                answer["reason"] = "The compliance interval reaches zero."
            elif support[best] < 0.65:
                answer["reason"] = "Several explanations remain plausible across history models."
            else:
                answer.update(
                    diagnosis=NAMES[best],
                    confidence=bracket._probability(support[best]),
                    reason="Cause probabilities average over five possible durations of load memory.",
                )
        return answer


def fit(records, times=TIMES):
    """Five linearizations for each (time constant, cause pattern), then normalize jointly."""
    measured = [r for r in records if r["action"] != "revise"]
    actions = [r["action"] for r in measured]
    scale = np.tile(bracket._SCALE, (len(times), 1))
    center = bracket._CENTER
    log_prior = np.tile(bracket._LOG_P, len(times))
    theta = np.broadcast_to(center, scale.shape)
    if not measured:
        cov = np.eye(7) * scale[:, :, None] ** 2
        return Fit(times, softmax(log_prior), theta, cov, 0, False)
    noise = np.array([r["sigma_mm"] for r in measured])
    y = np.array([r["value_mm"] for r in measured])
    extra = np.repeat(exposures(records, times), len(bracket._GROUP), axis=0)
    for _ in range(5):
        mean, jac = _response(theta, actions, extra)
        z = (y - mean + np.einsum("ijk,ik->ij", jac, theta - center)) / noise
        design = jac * scale[:, None, :] / noise[None, :, None]
        transpose = design.swapaxes(1, 2)
        precision = np.eye(7) + transpose @ design
        inv = np.linalg.inv(precision)
        beta = np.einsum("ijk,ik->ij", inv @ transpose, z)
        theta = center + scale * beta
    cov = scale[:, :, None] * inv * scale[:, None, :]
    mean, jac = _response(theta, actions, extra)
    rss = np.sum(((y - mean) / noise) ** 2, axis=1)
    mass = softmax(log_prior - 0.5 * (rss + np.sum(beta**2, axis=1) + np.linalg.slogdet(precision)[1]))
    broad = np.arange(len(bracket._GROUP) - 1, len(theta), len(bracket._GROUP))
    ranks = np.linalg.matrix_rank(jac[broad])
    df = len(actions) - ranks
    # A guard against gross mismatch. Searching several models changes its null distribution.
    bad = bool(np.all(df > 0) and np.all(gammaincc(df / 2, rss[broad] / 2) < 0.001))
    return Fit(times, mass, theta, cov, int(ranks.min()), bad)


def choose(records, choices, posterior=None, *, order=ORDER):
    if not choices:
        return None, "No more affordable actions."
    seen = Counter(r["action"] for r in records)
    if not any(a in choices or seen[a] for a in ("mount", "reference")):
        return None, "The offered gauges cannot separate specimen and support."
    for action in order:
        if seen[action]:
            seen[action] -= 1
        elif action in choices:
            return action, "Collect the time and load contrasts in the precomputed order."
    current = fit(records) if posterior is None else posterior
    flags = current.mass.reshape(len(current.times), -1).sum(axis=0)
    if "revise" in choices and flags @ bracket._FLAGS[:, 3] > 0.25:
        return "revise", "Allow curvature before interpreting the spring."
    readings = [a for a in choices if a != "revise"]
    if not readings or current.bad:
        return None, "Stop and review the recorded evidence."
    action = max(readings, key=lambda a: current._utility(records, a))
    return action, "Reduce uncertainty in compliance, drift and load memory per second."


def decide(records, choices):
    action, _ = choose(records, choices)
    return action or prediction(fit(records).estimate(records))
