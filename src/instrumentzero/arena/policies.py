"""Policy functions receive only the public observation prefix and offered menu."""

from __future__ import annotations

from collections import Counter

import numpy as np

from ..design import Action, acquisition, gaussian_update
from .inference import FLAGS, NOMINAL, forward, infer
from .protocol import MENU, OPTICAL, POLICIES

_FIXED = ("zero", "mid", "high", "calibrate", "reference", "mount", "low", "revise", "high")
_PAIR_LOSS = (FLAGS[:, None, :] != FLAGS[None, :, :]).sum(axis=2)


def _as_actions(settings, h):
    # The design engine expects displacement in m. In the joint model,
    # compliance is still coordinate 1, in mm/N.
    return [
        Action(MENU[a].force_n or 0.0, a, MENU[a].sigma_mm / 1000, MENU[a].cost_s, tuple(row / 1000))
        for a, row in zip(settings, h, strict=True)
    ]


def _original(records, choices):
    """Original two-parameter target-variance per cost on this force grid."""
    mu = np.array([0.0, 0.0135])
    cov = np.diag([0.00025**2, 0.003**2])

    def setting(a):
        f = MENU[a].force_n
        return Action(f, "video", MENU[a].sigma_mm / 1000, MENU[a].cost_s, (1.0, f))

    for r in records:
        if r["action"] in OPTICAL:
            mu, cov = gaussian_update(mu, cov, setting(r["action"]), r["value_mm"] / 1000)
    actions = [a for a in choices if a in OPTICAL]
    if not actions:
        return None
    return actions[int(acquisition(cov, [setting(a) for a in actions]).argmax())]


def contrasts(post, settings):
    """Pairwise squared Hellinger distances in one-step predictive space.

    Each pair is weighted by posterior mass and the number of disputed causes.
    A separate term rewards precision on tangent compliance.
    """
    means, h = forward(post.centers, settings)
    sigma2 = np.square([MENU[a].sigma_mm for a in settings])
    variance = sigma2 + np.einsum("ijk,ikl,ijl->ij", h, post.covariances, h)
    vi, vj = variance[:, None, :], variance[None, :, :]
    diff = means[:, None, :] - means[None, :, :]
    affinity = np.sqrt(2 * np.sqrt(vi * vj) / (vi + vj)) * np.exp(-(diff**2) / (4 * (vi + vj)))
    pairs = np.outer(post.weights, post.weights) * _PAIR_LOSS
    return np.einsum("ij,ijk->k", pairs, 1 - affinity)


def choose(records, choices, policy="contrast", *, posterior=None, separate=True):
    if policy not in POLICIES:
        raise ValueError(f"Choose a policy from {POLICIES}.")
    settings = [key for key in choices if key != "revise"]
    if policy == "target":
        return _original(records, settings), "Reduce apparent linear compliance variance per second."
    if policy in {"fixed", "endpoints"}:
        schedule = _FIXED if policy == "fixed" else ("zero", "high") * 6
        seen = Counter(r["action"] for r in records)
        for key in schedule:
            if seen[key]:
                seen[key] -= 1
            elif key in choices:
                return key, "Next affordable entry in the fixed schedule."
        return None, "The fixed schedule is complete."

    post = infer(records) if posterior is None else posterior
    curve = float(post.weights @ FLAGS[:, 3])
    if "revise" in choices and post.rank >= 4 and curve > 0.45:
        return "revise", "A curved response is plausible. Refit before attributing a slope change."
    if not settings:
        return None, "No further useful measurement fits the budget."

    if policy == "contrast":
        seen = {r["action"] for r in records}
        for a in ("zero", "mid", "high"):
            if a in settings and a not in seen:
                return a, "Anchor the optical offset, slope and curvature with three distinct loads."
    mean, cov = post.moments()
    _, h = forward(mean[None, :], settings)
    actions = _as_actions(settings, h[0])
    if policy in {"information", "target_joint"}:
        objective = "eig" if policy == "information" else "target"
        best = int(acquisition(cov, actions, objective=objective).argmax())
        reason = (
            "Maximize information about all five parameters per second."
            if policy == "information"
            else "Reduce specimen compliance variance per second, including nuisance parameters."
        )
        return settings[best], reason

    # Rank uses the nominal transfer map, with no credit for prior directions.
    observed = [r["action"] for r in records if r["action"] != "revise"]
    _, rows = forward(NOMINAL[None, :], observed + settings)
    base = rows[0, : len(observed)]
    independent = np.array(
        [np.linalg.matrix_rank(np.vstack([base, r])) > post.rank for r in rows[0, len(observed) :]]
    )
    separation = contrasts(post, settings) if separate else np.zeros(len(settings))
    precision = acquisition(cov, actions, cost_aware=False)
    gain = 2 * independent + separation + 0.18 * precision
    best = int(np.argmax(gain / np.array([a.cost_seconds for a in actions])))
    if independent[best]:
        reason = "Separate effects that still give the same readings with the current checks."
    elif separation[best] > 0.18 * precision[best]:
        reason = "The leading explanations predict different readings here."
    else:
        reason = "Reduce remaining stiffness uncertainty per second."
    return settings[best], reason
