"""Hidden-side simulation. Policies cannot query this through the trial service."""

from __future__ import annotations

import random
from dataclasses import dataclass
from itertools import combinations
from math import sqrt
from statistics import fmean

from .mechanics import settled_mm
from .protocol import LABELS, MENU, OPTICAL, available, check_seed, observation

DEV = ("nominal", *LABELS, "unresolved")
HELD = tuple("+".join(group) for n in (2, 3, 4) for group in combinations(LABELS, n))
KINDS = ("standard", "rattle", "carryover")
VERSION = "sim-arc-v1"


@dataclass(frozen=True)
class Case:
    seed: int
    phase: str
    kind: str
    condition: str
    compliance: float
    mount: float
    bias: float
    gain: float
    quadratic: float
    drift_mm: float = 0.0
    memory_mm_per_n: float = 0.0

    @property
    def gauges(self):
        return self.condition != "unresolved"

    @property
    def stiffness(self):
        return 1000 / self.compliance

    def response(self, f):
        if self.kind == "rattle":
            return settled_mm(self.stiffness, f)
        return f * (self.compliance + self.quadratic * f)

    def read(self, action, records, spent_s=None):
        """Four simulated readings per observation. Common noise by action and repeat."""
        if action not in available(records, self.gauges, spent_s):
            raise ValueError("Action unavailable, already revised or over budget.")
        spent = sum(r["cost_s"] for r in records) if spent_s is None else spent_s
        setting = MENU[action]
        raw = []
        if action != "revise":
            f = setting.force_n or 0.0
            if action in OPTICAL:
                # Add compliances before scaling. Separate multiplies turn
                # indistinguishable twins into a floating-point side channel.
                travel = ((self.compliance + self.mount) + self.quadratic * f) * f
                if self.kind == "rattle":
                    travel = self.response(f) + self.mount * f
                value = self.bias + self.gain * travel
            elif action == "reference":
                value = self.response(f)
            elif action == "mount":
                value = self.mount * f
            else:
                value = self.bias + self.gain * 10
            if (self.drift_mm or self.memory_mm_per_n) and action in (*OPTICAL, "calibrate"):
                previous = next((r["force_n"] or 0 for r in reversed(records) if r["action"] != "revise"), 0)
                value += self.memory_mm_per_n * previous + self.drift_mm * spent / 60
            index = sum(r["action"] == action for r in records)
            rng = random.Random(f"{VERSION}/{self.phase}/{self.seed}/read/{action}/{index}")
            raw = [rng.gauss(value, 2 * setting.sigma_mm) for _ in range(4)]
        return dict(
            observation(action, fmean(raw) if raw else None, spent), raw_mm=raw, calibration_version=VERSION
        )

    def reference(self):
        """Private tangent fixture with a separate noise stream and no common sensor."""
        rng = random.Random(f"{VERSION}/{self.phase}/{self.seed}/reference")
        offset = rng.uniform(-0.05, 0.05)
        force = [0.0, 0.2, 0.4]
        raw = [
            [rng.gauss(offset + self.compliance * f + self.quadratic * f * f, 0.008) for _ in range(4)]
            for f in force
        ]
        # Three-point forward derivative cancels offset and quadratic response.
        c = (-3 * fmean(raw[0]) + 4 * fmean(raw[1]) - fmean(raw[2])) / 0.4
        return dict(
            source_kind="simulated independent readout",
            force_n=force,
            raw_mm=raw,
            stiffness_n_m=1000 / c,
            compliance_se_mm_n=0.004 * sqrt(26) / 0.4,
        )

    def truth(self):
        explanation = {
            "unresolved": "Both differential gauges are unavailable. A spring change and a base change give the same curve.",
            "nominal": "Only small baseline variation and readout noise were present.",
            "specimen": "The initial spring compliance changed.",
            "mount": "The moving support contributed extra travel.",
            "sensor": "The optical zero and scale shifted.",
            "model": "A quadratic term changed the force response.",
        }
        reasons = [explanation[k] for k in self.condition.split("+")]
        if self.kind == "rattle":
            reasons[-1] = "The laboratory force loses leverage as the arm turns. The spring itself is linear."
        if self.kind == "history":
            reasons[reasons.index(explanation["sensor"])] = "The optical response is not stationary."
        if self.drift_mm:
            reasons.append("The optical readout depends on elapsed time.")
        if self.memory_mm_per_n:
            reasons.append("The optical readout depends on prior load.")
        return dict(
            truth=self.condition,
            stiffness_n_m=self.stiffness,
            explanation=" ".join(reasons),
            source_kind="simulation",
            reference=self.reference(),
        )


def make_case(seed, phase="development", kind="standard", condition=None, *, twin=None):
    """Generate one case. A service participant cannot select phase, seed or condition."""
    check_seed(seed)
    if phase not in ("development", "final") or kind not in KINDS:
        raise ValueError("Unknown phase or simulator.")
    rng = random.Random(f"{VERSION}/{phase}/{seed}/condition")
    pool = DEV if phase == "development" else DEV + HELD
    if kind == "rattle":
        pool = (
            ("model",)
            if phase == "development"
            else ("model", "specimen+model", "sensor+model", "mount+model")
        )
    if kind == "carryover":
        pool = ("sensor",) if phase == "development" else ("sensor", "specimen+sensor", "sensor+mount")
    if condition is None:
        condition = "mount" if (phase, seed, kind) == ("development", 42, "standard") else rng.choice(pool)
    if condition not in pool:
        raise ValueError("Condition is not part of this phase.")
    if condition == "unresolved":
        # The two possible worlds have identical laws for ALL available actions.
        if twin is None:
            twin = rng.randrange(2)
        return Case(seed, phase, kind, condition, 12.5 if twin else 14.0, 2.5 if twin else 1.0, 0.0, 1.0, 0.0)

    def signed(lo, hi):
        return rng.choice((-1, 1)) * rng.uniform(lo, hi)

    c = 12.5 + (signed(1.15, 3.0) if "specimen" in condition else rng.uniform(-0.06, 0.06))
    mount = 1 + (rng.uniform(0.75, 2.35) if "mount" in condition else rng.uniform(-0.03, 0.03))
    bias = signed(0.09, 0.32) if "sensor" in condition else rng.uniform(-0.012, 0.012)
    gain = 1 + (signed(0.035, 0.105) if "sensor" in condition else rng.uniform(-0.001, 0.001))
    curve = signed(1.4, 3.8) if "model" in condition and kind != "rattle" else 0.0
    return Case(
        seed,
        phase,
        kind,
        condition,
        c,
        mount,
        bias,
        gain,
        curve,
        0.20 if kind == "carryover" else 0.0,
        0.18 if kind == "carryover" else 0.0,
    )
