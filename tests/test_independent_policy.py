"""Participant checks derived solely from the public measurement equations."""

import itertools
import runpy
import unittest
from pathlib import Path

from instrumentzero.arena.protocol import BUDGET, LABELS, available, observation

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "arena" / "independent_policy.py"
decide = runpy.run_path(str(EXAMPLE))["decide"]
UNRESOLVED = dict(diagnosis="unresolved", confidence=0.0, stiffness_n_m=None, interval_n_m=None)


def play(c=12.5, b=0.0, g=1.0, m=1.0, q=0.0, high_error=0.0, drift=0.0, revise=True):
    readings = {
        "zero": b,
        "mid": b + g * (0.4 * (c + m) + 0.16 * q),
        "high": b + g * (0.8 * (c + m) + 0.64 * q) + high_error,
        "mount": 0.8 * m,
        "reference": 0.8 * c + 0.64 * q,
        "calibrate": b + g * 10,
        "revise": None,
    }
    records = []
    spent = 0
    for _ in range(16):
        choices = [a for a in available(records) if revise or a != "revise"]
        choice = decide(records, choices)
        if isinstance(choice, dict):
            return choice, records
        if choice not in choices:
            raise AssertionError(f"Invalid request {choice}")
        value = readings[choice]
        if choice == "zero" and records:
            value += drift
        row = observation(choice, value, spent)
        records.append(row)
        spent = row["end_s"]
    raise AssertionError("No submission")


class IndependentPolicyTest(unittest.TestCase):
    def test_all_noiseless_cause_sets(self):
        for flags in itertools.product((False, True), repeat=4):
            with self.subTest(flags=flags):
                specimen, sensor, mount, model = flags
                c = 14.0 if specimen else 12.5
                result, rows = play(
                    c=c,
                    b=-0.2 if sensor else 0.0,
                    g=1.05 if sensor else 1.0,
                    m=2.5 if mount else 1.0,
                    q=-2.0 if model else 0.0,
                )
                expected = "+".join(k for k, flag in zip(LABELS, flags, strict=True) if flag)
                self.assertEqual(result["diagnosis"], expected or "nominal")
                self.assertAlmostEqual(result["stiffness_n_m"], 1000 / c)
                lo, hi = result["interval_n_m"]
                self.assertTrue(1e-6 <= lo <= 1000 / c <= hi <= 1e6)
                self.assertTrue(0 < result["confidence"] <= 1.0)
                self.assertEqual(rows[-1]["action"] == "revise", model)
                self.assertLessEqual(rows[-1]["end_s"], BUDGET)
                self.assertEqual(decide(rows, []), result)

    def test_gauges_missing_or_budget_depleted(self):
        self.assertEqual(decide([], available([], gauges=False)), UNRESOLVED)
        self.assertEqual(decide([], []), UNRESOLVED)
        self.assertEqual(play(q=2.0, revise=False)[0], UNRESOLVED)

    def test_unsafe_inversion_or_conflicting_readings(self):
        for case in (dict(g=0.0), dict(c=0.01), dict(high_error=0.6), dict(drift=0.4)):
            with self.subTest(case=case):
                self.assertEqual(play(**case)[0], UNRESOLVED)
