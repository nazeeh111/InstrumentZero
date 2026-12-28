"""Public-seed development sandbox and private trial loop."""

from __future__ import annotations

from . import bracket, decay
from .conditions import EXPERIMENTS, generate
from .inference import infer
from .policies import choose
from .protocol import BUDGET, POLICIES, available, check_seed, menu
from .scoring import prediction, score

ORIGINAL_POLICIES = (*POLICIES, "bracket")
ALL_POLICIES = (*ORIGINAL_POLICIES, "decay")


def run_trial(case, policy):
    """No case object, index, phase, hidden reference or future value goes to choose()."""
    records = []
    while True:
        choices = available(records, case.gauges)
        if policy == "decay":
            action, _ = decay.choose(records, choices)
        elif policy == "bracket":
            action, _ = bracket.choose(records, choices)
        else:
            action, _ = choose(records, choices, policy)
        if action is None:
            break
        if action not in choices:
            raise ValueError("Policy selected an unavailable action.")
        records.append(case.read(action, records))
    if policy == "decay":
        estimate = decay.fit(records).estimate(records)
    elif policy == "bracket":
        estimate = bracket.estimate(records)
    else:
        estimate = infer(records).estimate()
    return dict(
        policy=policy,
        records=records,
        estimate=estimate,
        spent_s=sum(r["cost_s"] for r in records),
        result=score(prediction(estimate), case.truth()),
    )


def studio(payload):
    if not isinstance(payload, dict) or set(payload) - {"kind"} != {"seed", "policy", "actions", "finish"}:
        raise ValueError("Supply seed, policy, actions and finish.")
    seed = check_seed(payload["seed"])
    kind = payload.get("kind", "standard")
    policy, actions, finished = payload["policy"], payload["actions"], payload["finish"]
    if (
        type(finished) is not bool
        or policy not in ALL_POLICIES
        or kind not in EXPERIMENTS
        or not isinstance(actions, list)
        or len(actions) > 13
    ):
        raise ValueError("Invalid policy, action list or finish flag.")
    case = generate(seed, kind=kind)
    records = []
    for action in actions:
        if not isinstance(action, str):
            raise ValueError("Specify action identifiers.")
        records.append(case.read(action, records))
    spent = sum(r["cost_s"] for r in records)
    choices = [] if finished else available(records, case.gauges)
    if policy == "decay":
        post = decay.fit(records)
        estimate = post.estimate(records)
        next_action, reason = decay.choose(records, choices, post)
    elif policy == "bracket":
        estimate = bracket.estimate(records)
        next_action, reason = bracket.choose(records, choices)
    else:
        post = infer(records)
        estimate = post.estimate()
        next_action, reason = choose(records, choices, policy, posterior=post)
    if finished:
        next_action, reason = None, "Trial closed."
    return dict(
        source_kind="simulation",
        kind=kind,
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


def compare(seed, kind, *, legacy=False):
    """Run every public policy from empty history on a single public-seed case."""
    case = generate(seed, kind=kind)
    rows = []
    if legacy and kind == "relaxation":
        raise ValueError("Earlier comparison files did not have relaxation cases.")
    for policy in ORIGINAL_POLICIES if legacy else ALL_POLICIES:
        result = run_trial(case, policy)
        rows.append(
            dict(
                policy=policy,
                spent_s=result["spent_s"],
                actions=[r["action"] for r in result["records"]],
                submission=prediction(result["estimate"]),
                correct=result["result"]["correct"],
                score=result["result"]["score"],
            )
        )
    return dict(
        source_kind="simulation",
        kind=kind,
        seed=seed,
        budget_s=BUDGET,
        truth=case.condition,
        comparisons=rows,
        **({} if legacy else {"format": "instrumentzero-comparison-v2"}),
    )
