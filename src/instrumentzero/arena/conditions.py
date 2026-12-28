"""A decaying optical offset after loading, with a one-pulse amplitude control.

This module is private to the simulation. The participant has no access to
the time constant, switch settings, specimen or random seed through the API.
"""

from __future__ import annotations

import math
import random
from dataclasses import asdict, dataclass
from statistics import fmean

from .protocol import OPTICAL, check_seed
from .scenarios import BACKGROUNDS, SCENARIOS, VARIANTS, factorial_case, scenario
from .simulator import Case

EXPERIMENTS = (*SCENARIOS, "relaxation")


def load_history(records, start, tau, inherit=True):
    """Closed-form sum of responses to rectangular force pulses before start.

    Each measured step holds its force for the charged time. A scale check
    holds zero. Revision and any discarded-time gaps are unloaded intervals.
    The scale preserves the response to one isolated 6 s force pulse.
    """
    if not math.isfinite(tau) or tau <= 0:
        raise ValueError("Use a positive finite time constant.")
    normalizer = -math.expm1(-6 / tau)
    contributions = []
    for r in reversed(records):
        if r["action"] == "revise":
            continue
        gap = start - r["end_s"]
        if gap < 0:
            raise ValueError("A pulse cannot end after the requested readout.")
        step = (r["force_n"] or 0) * -math.expm1(-r["cost_s"] / tau)
        contributions.append(step * math.exp(-gap / tau) / normalizer)
        if not inherit:
            break
    return math.fsum(contributions)


@dataclass(frozen=True)
class RelaxingCase(Case):
    """Simulated residual response. Empty decay_times recovers the earlier one-step law."""

    decay_times: tuple[float, ...] = ()
    inherit: bool = True

    def read(self, action, records, spent_s=None):
        row = super().read(action, records, spent_s)
        if not self.decay_times or not self.memory_mm_per_n or action not in (*OPTICAL, "calibrate"):
            return row
        start = row["end_s"] - row["cost_s"]
        previous = next((r["force_n"] or 0 for r in reversed(records) if r["action"] != "revise"), 0)
        exposure = fmean(load_history(records, start, tau, self.inherit) for tau in self.decay_times)
        delta = self.memory_mm_per_n * (exposure - previous)
        raw = [x + delta for x in row["raw_mm"]]
        return {**row, "raw_mm": raw, "value_mm": fmean(raw)}

    def truth(self):
        result = super().truth()
        result["explanation"] = result["explanation"].replace(
            "The optical readout depends on prior load.", ""
        )
        if self.memory_mm_per_n:
            kind = "decaying load history" if self.inherit and self.decay_times else "the last load"
            result["explanation"] = result["explanation"].strip() + f" The optical readout depends on {kind}."
        result["history"] = {
            "drift_mm_per_min": self.drift_mm,
            "memory_mm_per_n": self.memory_mm_per_n,
            "decay_times_s": list(self.decay_times),
            "inherit": self.inherit,
        }
        return result


def with_history(base, times, inherit=True):
    if len(times) > 2 or any(not 0.1 <= t <= 120 for t in times):
        raise ValueError("Expected up to two time constants from 0.1 to 120 seconds.")
    return RelaxingCase(**asdict(base), decay_times=tuple(times), inherit=inherit)


def generate(seed, phase="development", kind="standard"):
    if kind != "relaxation":
        return scenario(seed, phase, kind)
    check_seed(seed)
    rng = random.Random(f"relaxation/1/{phase}/{seed}")
    backgrounds = BACKGROUNDS if phase == "final" else ("nominal", "specimen", "mount", "model")
    base = factorial_case(seed, phase, rng.choice(backgrounds), rng.choice(VARIANTS))
    times = (rng.uniform(3, 30),)
    if phase == "final" and rng.random() < 0.25:
        times = (rng.uniform(1.5, 4), rng.uniform(22, 40))
    return with_history(base, times if base.memory_mm_per_n else ())
