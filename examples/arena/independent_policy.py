"""A participant's direct contrasts for the simulated spring challenge.

Run from the project root after installing InstrumentZero:
    python examples/arena/independent_policy.py --ticket TICKET --local STORE
    python examples/arena/independent_policy.py --ticket TICKET --url ORIGIN

The thresholds and confidence are heuristics. The bounds propagate reading
noise through the selected response law and omit model selection uncertainty.
"""

import argparse
import json
from collections import Counter
from math import hypot, isfinite
from pathlib import Path

from instrumentzero.arena.protocol import MENU

# Bracket a trip to high load with repeated zero and midpoint readings. The
# last four seconds of the 58 s plan permit a quadratic response if needed.
PLAN = ("zero", "mid", "calibrate", "mount", "reference", "high", "zero", "mid")


def abstain():
    return dict(diagnosis="unresolved", confidence=0.0, stiffness_n_m=None, interval_n_m=None)


def decide(records: list, choices: list) -> str | dict:
    """Request measurements or return a four-field submission, including on resume."""
    counts = Counter(row["action"] for row in records)
    if any(not counts[a] and a not in choices for a in ("mount", "reference")):
        return abstain()  # This check uses both gauges, including a redundancy test.
    for action in PLAN:
        if not counts[action]:
            return action if action in choices else abstain()
        counts[action] -= 1

    readings = {}
    noise = {}
    for action in dict.fromkeys(PLAN):
        values = [r["value_mm"] for r in records if r["action"] == action]
        sigma = MENU[action].sigma_mm
        if not all(isfinite(x) for x in values) or max(values) - min(values) > 3.5 * hypot(sigma, sigma):
            return abstain()
        readings[action] = sum(values) / len(values)
        noise[action] = sigma / len(values) ** 0.5

    z, mid, standard, base, spring, high = (readings[a] for a in PLAN[:6])
    sz, sm, sa, sb, sr, sh = (noise[a] for a in PLAN[:6])
    gain = (standard - z) / 10
    if gain <= 3 * hypot(sa, sz) / 10:
        return abstain()

    # The two gauges sum to the optical excursion at full load, even with
    # curvature. Propagate shared zero and standard errors only once.
    ratio = (spring + base) / 10
    check_sd = hypot(sh, (1 - ratio) * sz, ratio * sa, gain * sr, gain * sb)
    if abs(high - z - gain * (spring + base)) > 3.5 * check_sd:
        return abstain()

    # Flatten the optical midpoint into mm. The full-minus-double-mid
    # contrast equals 0.32 Q. Subtracting twice this from spring gives 0.8 C.
    x = (mid - z) / gain
    sx = hypot(sm, (1 - x / 10) * sz, x * sa / 10) / gain
    bend = spring + base - 2 * x
    tangent = spring - 2 * bend
    # Noise plus nominal scatter from the public specification, in mm.
    bend_sd = hypot(sr, sb, 2 * sx, 0.32 * 0.025)
    tangent_sd = hypot(sr, 2 * sb, 4 * sx)
    linear_sd = hypot(sr, 0.64 * 0.025)
    bend_z = abs(bend) / bend_sd
    tangent_z = abs(tangent - 10) / hypot(tangent_sd, 0.8 * 0.045)
    linear_z = abs(spring - 10) / hypot(linear_sd, 0.8 * 0.045)

    # For a changed endpoint, compare which single change leaves the smaller
    # residual. Two large residuals indicate a joint specimen and model change.
    curved = bend_z > 3 or (linear_z > 3 and bend_z > tangent_z)
    if curved and not counts["revise"]:
        return "revise" if "revise" in choices else abstain()
    specimen_z = tangent_z if curved else linear_z
    sensor_z = hypot(z / hypot(sz, 0.012), (standard - 10) / hypot(sa, 0.012, 0.015))
    mount_z = abs(base - 0.8) / hypot(sb, 0.8 * 0.024)
    flags = {"specimen": specimen_z > 3, "sensor": sensor_z > 3.5, "mount": mount_z > 3, "model": curved}

    travel, sd = (tangent, tangent_sd) if curved else (spring, linear_sd)
    if travel <= 2 * sd:
        return abstain()
    lo, hi = 800 / (travel + 2 * sd), 800 / (travel - 2 * sd)
    if not 1e-6 <= lo <= hi <= 1e6:
        return abstain()
    margin = min(abs(specimen_z - 3), abs(sensor_z - 3.5), abs(mount_z - 3), abs(bend_z - 3))
    if linear_z > 3 and bend_z <= 3:
        margin = min(margin, abs(bend_z - tangent_z))
    return dict(
        diagnosis="+".join(k for k, present in flags.items() if present) or "nominal",
        confidence=0.5 + 0.45 * min(1.0, margin / 2),
        stiffness_n_m=800 / travel,
        interval_n_m=[lo, hi],
    )


def main():
    from instrumentzero.arena.client import Client
    from instrumentzero.arena.transport import local

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ticket", required=True, type=Path)
    connection = parser.add_mutually_exclusive_group(required=True)
    connection.add_argument("--url")
    connection.add_argument("--local", type=Path)
    args = parser.parse_args()
    ticket = json.loads(args.ticket.read_text(encoding="utf-8"))
    if args.local:
        with local(args.local) as request:
            state = Client(ticket, transport=request).play(decide)
    else:
        state = Client(ticket, url=args.url).play(decide)
    print(json.dumps(state, indent=2))


if __name__ == "__main__":
    main()
