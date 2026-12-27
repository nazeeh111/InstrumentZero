"""Shared, public contract. This module contains no hidden case or generator."""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass

BUDGET = 60
LABELS = ("specimen", "sensor", "mount", "model")
POLICIES = ("contrast", "fixed", "target", "information", "endpoints", "target_joint")
GAUGES = {"mount", "reference"}


@dataclass(frozen=True)
class Setting:
    label: str
    cost_s: int
    force_n: float | None
    sigma_mm: float | None
    description: str


MENU = {
    "zero": Setting("Zero load", 5, 0.0, 0.04, "Check the unloaded optical origin."),
    "low": Setting("Low load", 5, 0.2, 0.04, "Read the optical scale at a quarter of full load."),
    "mid": Setting("Half load", 5, 0.4, 0.04, "Test the midpoint against the endpoint line."),
    "high": Setting("Full load", 6, 0.8, 0.04, "Read the loaded arm and mount together."),
    "calibrate": Setting("Check scale", 8, None, 0.03, "Read a rigid 10 mm optical standard."),
    "reference": Setting(
        "Spring gauge", 11, 0.8, 0.035, "Measure spring travel relative to the pivot independently."
    ),
    "mount": Setting("Mount gauge", 9, 0.8, 0.025, "Measure support motion independently of the spring."),
    "revise": Setting(
        "Revise model", 4, None, None, "Allow a quadratic response and refit all observations."
    ),
}
OPTICAL = tuple(key for key in MENU if key in {"zero", "low", "mid", "high"})


def label(flags):
    return "+".join(name for name, include in zip(LABELS, flags, strict=True) if include) or "nominal"


def check_seed(value):
    if type(value) is not int or not 0 <= value < 2**31:
        raise ValueError("Use a 31-bit nonnegative integer seed.")
    return value


def valid_number(value, low, high):
    return type(value) in (int, float) and low <= value <= high and math.isfinite(value)


def available(records, gauges=True, spent_s=None):
    """The cost clock includes any supervisor-debited, discarded attempts."""
    spent = sum(r["cost_s"] for r in records) if spent_s is None else spent_s
    revised = any(r["action"] == "revise" for r in records)
    return [
        a
        for a, s in MENU.items()
        if s.cost_s + spent <= BUDGET and (gauges or a not in GAUGES) and (a != "revise" or not revised)
    ]


def menu(choices):
    return [dict(asdict(setting), id=key, available=key in choices) for key, setting in MENU.items()]


def observation(action, value_mm, start_s):
    """Convert a bounded settled reading into an observation with a unit and a cost."""
    if not isinstance(action, str) or action not in MENU:
        raise ValueError("Unknown setting.")
    if (action == "revise" and value_mm is not None) or (
        action != "revise" and not valid_number(value_mm, -4.0, 25.0)
    ):
        raise ValueError("Expected a finite reading in range, or null for a model revision.")
    setting = MENU[action]
    return dict(
        action=action,
        value_mm=value_mm,
        force_n=setting.force_n,
        sigma_mm=setting.sigma_mm,
        cost_s=setting.cost_s,
        end_s=start_s + setting.cost_s,
    )
