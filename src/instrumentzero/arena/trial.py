"""Public-seed development sandbox and private trial loop."""

from __future__ import annotations

from .inference import infer
from .policies import choose
from .protocol import BUDGET, POLICIES, available, check_seed, menu
from .scoring import prediction, score
from .simulator import make_case


def run_trial(case, policy):
    """No case object, index, phase, hidden reference or future value goes to choose()."""
    records = []
    while True:
        choices = available(records, case.gauges)
        action, _ = choose(records, choices, policy)
        if action is None:
            break
        if action not in choices:
            raise ValueError("Policy selected an unavailable action.")
        records.append(case.read(action, records))
    estimate = infer(records).estimate()
    return dict(
        policy=policy,
        records=records,
        estimate=estimate,
        spent_s=sum(r["cost_s"] for r in records),
        result=score(prediction(estimate), case.truth()),
    )


def studio(payload):
    if not isinstance(payload, dict) or set(payload) != {"seed", "policy", "actions", "finish"}:
        raise ValueError("Supply seed, policy, actions and finish.")
    seed = check_seed(payload["seed"])
    policy, actions, finished = payload["policy"], payload["actions"], payload["finish"]
    if (
        type(finished) is not bool
        or policy not in POLICIES
        or not isinstance(actions, list)
        or len(actions) > 13
    ):
        raise ValueError("Invalid policy, action list or finish flag.")
    case = make_case(seed)
    records = []
    for action in actions:
        if not isinstance(action, str):
            raise ValueError("Specify action identifiers.")
        records.append(case.read(action, records))
    spent = sum(r["cost_s"] for r in records)
    choices = [] if finished else available(records, case.gauges)
    post = infer(records)
    estimate = post.estimate()
    next_action, reason = (
        (None, "Trial closed.") if finished else choose(records, choices, policy, posterior=post)
    )
    return dict(
        source_kind="simulation",
        seed=seed,
        policy=policy,
        budget_s=BUDGET,
        spent_s=spent,
        remaining_s=BUDGET - spent,
        actions=menu(choices),
        records=records,
        estimate=estimate,
        recommendation=dict(action=next_action, reason=reason),
        result=score(prediction(estimate), case.truth()) if finished else None,
    )
