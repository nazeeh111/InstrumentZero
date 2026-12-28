"""The blind participant submits once. Only the scorer reads the hidden reference."""

from __future__ import annotations

from itertools import product

from .protocol import label, valid_number

DECISIONS = frozenset(map(label, product([False, True], repeat=4))) | {"unresolved"}
FIELDS = ("diagnosis", "confidence", "stiffness_n_m", "interval_n_m")


def prediction(estimate):
    return {k: estimate[k] for k in FIELDS}


def validate_submission(answer):
    if not isinstance(answer, dict) or set(answer) != set(FIELDS):
        raise ValueError("Supply only diagnosis, confidence, stiffness_n_m and interval_n_m.")
    name, confidence, k, bounds = (answer[k] for k in FIELDS)
    if not isinstance(name, str) or name not in DECISIONS or not valid_number(confidence, 0, 1):
        raise ValueError("Use a canonical diagnosis and a finite probability from zero to one.")
    if name == "unresolved" and confidence != 0:
        raise ValueError("Abstentions have zero confidence in a specific cause.")
    if k is None and bounds is None:
        if name != "unresolved":
            raise ValueError("A diagnosis must include a stiffness and its interval.")
        return
    if (
        not valid_number(k, 1e-6, 1e6)
        or not isinstance(bounds, list)
        or len(bounds) != 2
        or not all(valid_number(x, 1e-6, 1e6) for x in bounds)
        or not bounds[0] <= k <= bounds[1]
    ):
        raise ValueError("Use a positive finite stiffness inside a two-sided interval, in N/m.")


def score(answer, reference):
    validate_submission(answer)
    truth = reference["truth"]
    if truth not in DECISIONS:
        raise ValueError("Invalid adjudicated cause.")
    target = reference["stiffness_n_m"]
    if not valid_number(target, 1e-6, 1e6):
        raise ValueError("Expected a positive stiffness reference.")
    k, bounds = answer["stiffness_n_m"], answer["interval_n_m"]
    correct = answer["diagnosis"] == truth and (truth != "unresolved" or k is None)
    false_confident = not correct and answer["confidence"] >= 0.9
    error = coverage = width = interval_loss = None
    if truth == "unresolved":
        # Observational twins may have different stiffnesses. Do not reward
        # guessing either of them, even if its value happens to match the key.
        points = 100 * correct
    else:
        points = 70 * correct
        if k is not None:
            error = abs(k - target) / target
            lo, hi = bounds
            coverage = lo <= target <= hi
            width = (hi - lo) / target
            interval_loss = width + 40 * max(lo - target, target - hi, 0.0) / target
            points += 20 * max(0, 1 - error / 0.10) + 10 * max(0, 1 - interval_loss / 0.40)
    return dict(
        **reference,
        correct=correct,
        false_confident=false_confident,
        relative_error=error,
        interval_covered=coverage,
        relative_width=width,
        interval_loss=interval_loss,
        score=round(max(0.0, points - 20 * false_confident), 6),
    )


def validate_evidence(answer, records):
    """Require an identifiable design, independent of the participant estimator."""
    import numpy as np

    from .inference import NOMINAL, forward

    validate_submission(answer)
    if answer["stiffness_n_m"] is None:
        return
    actions = [r["action"] for r in records]
    measured = [a for a in actions if a != "revise"]
    if len(measured) < 5 or np.linalg.matrix_rank(forward(NOMINAL[None, :], measured)[1][0]) < 5:
        raise ValueError("A stiffness submission needs five independent measurement directions.")
    if "model" in answer["diagnosis"] and "revise" not in actions:
        raise ValueError("A model change diagnosis requires a completed revision.")
