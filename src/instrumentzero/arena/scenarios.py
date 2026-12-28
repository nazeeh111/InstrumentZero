"""Public task families and hidden construction for independent time and memory checks."""

from __future__ import annotations

import random
from dataclasses import replace
from itertools import product

from .protocol import LABELS, check_seed, label
from .simulator import KINDS, make_case

SCENARIOS = (*KINDS, "mixed")
BACKGROUNDS = tuple(label((c, False, m, q)) for c, m, q in product((False, True), repeat=3))
VARIANTS = tuple(product((False, True), repeat=3))


def factorial_case(seed, phase, background, effects):
    """Cross static scale and zero, clock drift and one-step load memory.

    The seed binds one apparatus, its two signed amplitudes, and the table
    of readout noise. Only the three private toggles differ between variants.
    """
    if background not in BACKGROUNDS or effects not in VARIANTS:
        raise ValueError("Unsupported background or optical condition.")
    base = make_case(seed, phase, condition=background)
    static, drift, memory = effects
    rng = random.Random(f"signed-arc/1/{phase}/{seed}")
    # Separate parameter seed, same noise stream in all eight variants.
    shifted = make_case(rng.randrange(2**31), phase, condition="sensor")
    d = rng.choice((-1, 1)) * rng.uniform(0.05, 0.35)
    h = rng.choice((-1, 1)) * rng.uniform(0.045, 0.315)
    active = {k for k in LABELS if k in background.split("+")}
    if any(effects):
        active.add("sensor")
    return replace(
        base,
        kind="history" if (memory or drift) and not static else "standard",
        condition=label(k in active for k in LABELS),
        gain=shifted.gain if static else base.gain,
        bias=shifted.bias if static else base.bias,
        drift_mm=d if drift else 0.0,
        memory_mm_per_n=h if memory else 0.0,
    )


def scenario(seed, phase="development", kind="standard"):
    """Dispatch legacy cases unchanged. Mixed sessions do not disclose the active effects."""
    if kind != "mixed":
        return make_case(seed, phase, kind)
    check_seed(seed)
    rng = random.Random(f"mixed/1/{phase}/{seed}")
    if rng.randrange(9) == 0:
        return make_case(seed, phase, condition="unresolved")
    backgrounds = BACKGROUNDS if phase == "final" else ("nominal", "specimen", "mount", "model")
    return factorial_case(seed, phase, rng.choice(backgrounds), rng.choice(VARIANTS))
