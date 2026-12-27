"""Independent simulation stressor for the arena. No sensor, mount, or physical actuation.

A torsional spring turns a massless arm in a horizontal plane. A force fixed in
the lab frame loses leverage as the arm turns. The observed coordinate is arc
length. See docs/arena/MECHANICS.md for assumptions and numerical checks.
"""

from __future__ import annotations

import math
from collections.abc import Iterator
from functools import lru_cache
from numbers import Real

LENGTH_M = 0.04
MASS_KG = 0.02
DAMPING_KG_S = 1.2
STEP_S = 0.001
STEPS = 1000


def _bounded(name: str, value: float, lo: float, hi: float) -> float:
    if isinstance(value, bool) or not isinstance(value, Real) or not lo <= value <= hi:
        raise ValueError(f"{name} must be a finite number in [{lo}, {hi}]")
    return float(value)


def _parameters(stiffness_n_m: float, force_n: float) -> tuple[float, float]:
    return _bounded("stiffness_n_m", stiffness_n_m, 25, 250), _bounded("force_n", force_n, 0, 0.8)


def _rattle(
    k: float, force: float, h: float, steps: int, damping: float
) -> Iterator[tuple[float, float, float, float, float]]:
    """Yield Cartesian constrained states and angle, including the initial rest state."""
    length = LENGTH_M
    x, y, vx, vy, theta = length, 0.0, 0.0, 0.0, 0.0
    # Split exact linear drag symmetrically around each conservative RATTLE step.
    drag = math.exp(-damping * h / (2 * MASS_KG))
    kick = h / (2 * MASS_KG)
    yield x, y, vx, vy, theta
    for _ in range(steps):
        # Half kick from the tangential spring force and the constant +y load.
        ux = drag * vx + kick * k * theta * y
        uy = drag * vy + kick * (force - k * theta * x)

        # The first constraint impulse is along the OLD radius. Keep the
        # transverse displacement and solve the circle for the near root.
        radius = math.hypot(x, y)
        nx, ny = x / radius, y / radius
        transverse = h * (nx * uy - ny * ux)
        if abs(transverse) >= length:
            raise ArithmeticError("RATTLE position constraint has no unique forward branch")
        radial = math.sqrt(length**2 - transverse**2)
        x1, y1 = radial * nx - transverse * ny, radial * ny + transverse * nx
        theta = math.atan2(y1, x1)

        # Use the constraint-corrected chord velocity. Kick, project onto
        # the NEW tangent, and complete the second exact drag half step.
        wx = (x1 - x) / h + kick * k * theta * y1
        wy = (y1 - y) / h + kick * (force - k * theta * x1)
        normal = (x1 * wx + y1 * wy) / length**2
        vx, vy = drag * (wx - normal * x1), drag * (wy - normal * y1)
        x, y = x1, y1
        yield x, y, vx, vy, theta


@lru_cache(maxsize=4096)
def _settled(k: float, force: float) -> float:
    for state in _rattle(k, force, STEP_S, STEPS, DAMPING_KG_S):
        pass
    _, _, vx, vy, theta = state
    residual = force * math.cos(theta) - k * LENGTH_M * theta
    if math.hypot(vx, vy) > 1e-8 or abs(residual) > 1e-8:
        raise ArithmeticError("RATTLE trajectory did not settle within one simulated second")
    return 1000 * (LENGTH_M * theta)


def settled_mm(stiffness_n_m: float, force_n: float) -> float:
    """Return final noise-free arc length in mm after a step from rest, without mount motion."""
    return _settled(*_parameters(stiffness_n_m, force_n))


def trajectory(
    stiffness_n_m: float = 80.0,
    force_n: float = 0.8,
    *,
    step_s: float = STEP_S,
    duration_s: float = STEP_S * STEPS,
    damping_kg_s: float = DAMPING_KG_S,
) -> dict:
    """Simulate a step load. Return all samples and the worst constraint residuals."""
    k, force = _parameters(stiffness_n_m, force_n)
    h = _bounded("step_s", step_s, 0.00005, 0.004)
    duration = _bounded("duration_s", duration_s, h, 10)
    damping = _bounded("damping_kg_s", damping_kg_s, 0, 3)
    steps = round(duration / h)
    if steps > 20_000 or not math.isclose(steps * h, duration, rel_tol=1e-12):
        raise ValueError("duration_s must be an integer multiple of step_s, up to 20000 steps")

    samples = []
    max_radius_error = max_radial_speed = 0.0
    for i, (x, y, vx, vy, theta) in enumerate(_rattle(k, force, h, steps, damping)):
        arc = LENGTH_M * theta
        max_radius_error = max(max_radius_error, abs(math.hypot(x, y) - LENGTH_M))
        max_radial_speed = max(max_radial_speed, abs(x * vx + y * vy) / LENGTH_M)
        samples.append(
            {
                "time_s": i * h,
                "x_m": x,
                "y_m": y,
                "vx_m_s": vx,
                "vy_m_s": vy,
                "arc_mm": 1000 * arc,
                "energy_j": 0.5 * MASS_KG * (vx**2 + vy**2) + 0.5 * k * arc**2 - force * y,
            }
        )
    return {
        "source_kind": "simulation",
        "method": "Cartesian RATTLE with split viscous damping",
        "stiffness_n_m": k,
        "force_n": force,
        "length_m": LENGTH_M,
        "mass_kg": MASS_KG,
        "damping_kg_s": damping,
        "step_s": h,
        "duration_s": steps * h,
        "max_radius_error_m": max_radius_error,
        "max_radial_speed_m_s": max_radial_speed,
        "final_arc_mm": samples[-1]["arc_mm"],
        "samples": samples,
    }


def verify() -> dict:
    """Compare the nominal challenge to an angular integrator and a static root solve."""
    from scipy.integrate import solve_ivp
    from scipy.optimize import brentq

    k, force = 80.0, 0.8
    inertia = MASS_KG * LENGTH_M**2
    torsion = k * LENGTH_M**2
    friction = DAMPING_KG_S * LENGTH_M**2

    def angular_rhs(_time, state):
        angle, omega = state
        torque = force * LENGTH_M * math.cos(angle) - torsion * angle - friction * omega
        return omega, torque / inertia

    angular = solve_ivp(
        angular_rhs, (0, 1), (0, 0), method="DOP853", dense_output=True, rtol=1e-12, atol=1e-14
    )
    if not angular.success:
        raise ArithmeticError(angular.message)
    angle = brentq(lambda a: torsion * a - force * LENGTH_M * math.cos(a), 0, math.pi / 2, xtol=1e-15)
    equilibrium = 1000 * LENGTH_M * angle
    convergence = []
    for h in (0.002, STEP_S, 0.0005, 0.00025):
        run = trajectory(k, force, step_s=h)
        times = [s["time_s"] for s in run["samples"]]
        reference = 1000 * LENGTH_M * angular.sol(times)[0]
        error = max(abs(s["arc_mm"] - a) for s, a in zip(run["samples"], reference, strict=True))
        order = math.log2(convergence[-1]["max_arc_error_mm"] / error) if convergence else None
        convergence.append(
            {
                "step_s": h,
                "max_arc_error_mm": float(error),
                "observed_order": order,
                "max_radius_error_m": run["max_radius_error_m"],
                "max_radial_speed_m_s": run["max_radial_speed_m_s"],
            }
        )
    final = settled_mm(k, force)
    curvature = final - 2 * settled_mm(k, force / 2) + settled_mm(k, 0)
    conservative = trajectory(k, force, damping_kg_s=0.0)
    energy_error = max(abs(s["energy_j"]) for s in conservative["samples"])
    return {
        "source_kind": "simulation",
        "stiffness_n_m": k,
        "force_n": force,
        "tangent_arc_mm": 1000 * force / k,
        "rattle_arc_mm": final,
        "second_difference_mm": curvature,
        "equilibrium_arc_mm": equilibrium,
        "absolute_equilibrium_error_mm": abs(final - equilibrium),
        "convergence": convergence,
        "conservative_max_energy_error_j": energy_error,
        "conservative_relative_energy_error": energy_error / (0.5 * force**2 / k),
    }
