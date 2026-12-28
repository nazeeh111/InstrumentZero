"""Offline replay of a saved Lab trial, public-seed CLI run or recorded comparison."""

from __future__ import annotations

from math import isclose

from .conditions import generate
from .queue import check_reset_pair
from .recorded import replay
from .scoring import prediction
from .service import verify_receipt
from .trial import ALL_POLICIES, compare, run_trial, studio


def matches(expected, actual):
    """JSON numeric comparison with a small tolerance for different BLAS libraries."""
    if isinstance(expected, dict):
        return (
            isinstance(actual, dict)
            and expected.keys() == actual.keys()
            and all(matches(expected[k], actual[k]) for k in expected)
        )
    if isinstance(expected, list):
        return (
            isinstance(actual, list)
            and len(expected) == len(actual)
            and all(matches(x, y) for x, y in zip(expected, actual, strict=True))
        )
    if isinstance(expected, float):
        return type(actual) in (int, float) and isclose(expected, actual, rel_tol=1e-8, abs_tol=1e-10)
    return type(actual) is type(expected) and expected == actual


def verify_workspace(obj):
    if (
        set(obj) != {"format", "evidence", "request", "prefill", "choices", "response"}
        or obj["evidence"] != "simulation"
    ):
        raise ValueError("Expected a Lab simulation export.")
    request = obj["request"]
    prefill = obj["prefill"]
    choices = obj["choices"]
    original = studio(request)
    if obj["format"] == "instrumentzero-arena-v1":
        if "kind" in request:
            raise ValueError("Earlier workspaces only support standard springs.")
        original.pop("kind")
    elif obj["format"] != "instrumentzero-arena-v2":
        raise ValueError("Unknown Lab format.")
    if not matches(original, obj["response"]):
        raise ValueError("Lab measurements, result or settings changed.")
    opening = ["zero", "mid", "high"] if prefill else []
    actions = request["actions"]
    if (
        type(prefill) is not bool
        or actions[: len(opening)] != opening
        or not isinstance(choices, list)
        or len(choices) != len(actions)
    ):
        raise ValueError("Opening sequence or choice history changed.")
    for i, source in enumerate(choices):
        if i < len(opening):
            if source != "opening":
                raise ValueError("Incorrect opening-step attribution.")
        elif source != "manual":
            if source not in ALL_POLICIES:
                raise ValueError("Unsupported policy in trial history.")
            step = studio(dict(request, actions=actions[:i], policy=source, finish=False))
            if step["recommendation"]["action"] != actions[i]:
                raise ValueError("Recorded action does not match the named policy.")
    # A manual step is an allowed request, not proof of who chose it.
    return dict(
        verified=True,
        source_kind="simulation",
        finished=request["finish"],
        spent_s=original["spent_s"],
        diagnosis=original["estimate"]["diagnosis"],
        score=original["result"]["score"] if original["result"] else None,
    )


def verify_run(obj):
    seed, kind, policy = obj["seed"], obj["kind"], obj["policy"]
    if policy not in ALL_POLICIES:
        raise ValueError("Unknown acquisition policy.")
    result = run_trial(generate(seed, kind=kind), policy)
    if not matches(dict(source_kind="simulation", phase="development", seed=seed, kind=kind, **result), obj):
        raise ValueError("The saved run differs from a fresh replay.")
    return dict(
        verified=True,
        source_kind="simulation",
        policy=policy,
        spent_s=result["spent_s"],
        diagnosis=result["estimate"]["diagnosis"],
        score=result["result"]["score"],
    )


def verify_archive(obj, data_dir):
    result = replay(data_dir)
    if not matches(result, obj):
        raise ValueError("Archived comparison differs from the raw inputs.")
    return dict(
        verified=True,
        source_kind="recorded replay",
        count=result["recorded"]["count"],
        diagnosis=result["recorded"]["diagnosis"],
        rmse_n=result["recorded"]["rmse_n"],
    )


def verify_demo(obj):
    if (
        set(obj) != {"source_kind", "policy", "matched_after_reset", "kind", "seed", "runs", "summary"}
        or obj["source_kind"] != "simulation"
        or obj["policy"] not in ALL_POLICIES
        or obj["matched_after_reset"] is not True
        or not isinstance(obj["runs"], list)
        or len(obj["runs"]) != 2
        or any(set(run) != {"receipt", "verified"} for run in obj["runs"])
    ):
        raise ValueError("Invalid demonstration metadata.")
    fresh = run_trial(generate(obj["seed"], kind=obj["kind"]), obj["policy"])
    for run in obj["runs"]:
        trial = run["receipt"]["trial"]
        report = verify_receipt(run["receipt"])
        if (
            trial["phase"] != "development"
            or trial["generator"]["seed"] != obj["seed"]
            or trial["generator"]["kind"] != obj["kind"]
            or not matches(report, run["verified"])
            or not matches(report, obj["summary"])
            or not matches(prediction(fresh["estimate"]), trial["submission"])
            or not matches(fresh["records"], trial["records"])
            or not matches(fresh["result"], trial["result"])
        ):
            raise ValueError("Reset replay or policy mismatch.")
    a, b = (run["receipt"] for run in obj["runs"])
    if a["trial"]["session"] == b["trial"]["session"] or a["events"][-1]["id"] + 1 != b["events"][0]["id"]:
        raise ValueError("Two consecutive, distinct trials are required.")
    check_reset_pair(a["reset"], a["events"][-1]["at"], b["reset"])
    return dict(**report, matched_after_reset=True)


def verify(obj, data_dir):
    if "comparisons" in obj:
        if not matches(compare(obj["seed"], obj["kind"], legacy="format" not in obj), obj):
            raise ValueError("Comparison does not reproduce.")
        return dict(verified=True, source_kind="simulation", policies=len(obj["comparisons"]))
    if "format" in obj:
        return verify_workspace(obj)
    if obj.get("source_kind") == "recorded replay":
        return verify_archive(obj, data_dir)
    if obj.get("phase") == "development" and "policy" in obj:
        return verify_run(obj)
    if "runs" in obj:
        return verify_demo(obj)
    return verify_receipt(obj)
