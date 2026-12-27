"""Independent coordinate, equilibrium, and conservation checks for the virtual arm."""

import json
import math

import pytest

from instrumentzero.arena.mechanics import settled_mm, trajectory, verify


def test_nominal_transient_and_convergence():
    report = verify()
    json.dumps(report, allow_nan=False)
    assert report["source_kind"] == "simulation"
    assert report["absolute_equilibrium_error_mm"] < 1e-8
    assert 0.29 < report["tangent_arc_mm"] - report["rattle_arc_mm"] < 0.30
    assert report["second_difference_mm"] == pytest.approx(-0.21618222433, abs=1e-9)
    refinement = report["convergence"]
    assert [row["step_s"] for row in refinement] == [0.002, 0.001, 0.0005, 0.00025]
    assert refinement[1]["max_arc_error_mm"] < 0.01
    assert all(1.95 < row["observed_order"] < 2.05 for row in refinement[1:])
    assert report["conservative_relative_energy_error"] < 0.002


def test_linear_mount_shift_and_constant_offset_cancel_in_curvature_contrast():
    def contrast(offset_mm, compliance_mm_n):
        y = [settled_mm(80, f) + offset_mm + f * compliance_mm_n for f in (0, 0.4, 0.8)]
        return y[2] - 2 * y[1] + y[0]

    assert contrast(-0.4, 1.5) == pytest.approx(contrast(0, 0), abs=1e-12)
    assert contrast(0, 0) < -0.2


@pytest.mark.parametrize("k", [25.0, 80.0, 250.0])
@pytest.mark.parametrize("force", [0.0, 0.2, 0.53, 0.8])
def test_equilibrium_and_cartesian_constraints(k, force):
    run = trajectory(k, force)
    arc_mm = settled_mm(k, force)
    assert run["final_arc_mm"] == pytest.approx(arc_mm, abs=1e-12)
    assert 0 <= arc_mm <= 1000 * force / k
    assert k * arc_mm / 1000 == pytest.approx(force * math.cos(arc_mm / 40), abs=1e-9)
    assert run["max_radius_error_m"] < 1e-15
    assert run["max_radial_speed_m_s"] < 1e-14
    for sample in run["samples"][::10]:
        angle = sample["arc_mm"] / 40
        assert sample["x_m"] == pytest.approx(0.04 * math.cos(angle), abs=1e-14)
        assert sample["y_m"] == pytest.approx(0.04 * math.sin(angle), abs=1e-14)
        assert abs(sample["x_m"] * sample["vx_m_s"] + sample["y_m"] * sample["vy_m_s"]) < 1e-15


def test_step_command_and_undamped_oscillation():
    run = trajectory(duration_s=0.2, damping_kg_s=0)
    samples = run["samples"]
    assert len(samples) == 201
    assert samples[0]["energy_j"] == 0
    # Initial acceleration F/m is entirely tangent. RATTLE's radial
    # correction preserves the first step's transverse displacement.
    assert samples[1]["y_m"] == pytest.approx(0.5 * (0.8 / 0.02) * 0.001**2)
    assert max(s["arc_mm"] for s in samples) > 18
    assert min(s["arc_mm"] for s in samples[75:120]) < 0.1
    for s in samples:
        energy = (
            0.01 * (s["vx_m_s"] ** 2 + s["vy_m_s"] ** 2) + 40 * (s["arc_mm"] / 1000) ** 2 - 0.8 * s["y_m"]
        )
        assert energy == pytest.approx(s["energy_j"], abs=1e-15)
        assert abs(energy) < 8e-6


def test_zero_load_after_nonzero_command_resets_exactly():
    settled_mm(80, 0.8)
    assert settled_mm(80, 0) == 0
    assert all(s["arc_mm"] == 0 for s in trajectory(force_n=0)["samples"])
    with pytest.raises(ValueError):
        settled_mm(80, False)  # Must not alias cached zero.


@pytest.mark.parametrize(
    "kwargs",
    [
        {"stiffness_n_m": 24.9},
        {"stiffness_n_m": 251},
        {"force_n": 0.801},
        {"force_n": -0.1},
        {"force_n": math.nan},
        {"force_n": "0.2"},
        {"step_s": math.inf},
        {"step_s": 0},
        {"duration_s": 0.0005},
        {"duration_s": 0.0105},
        {"duration_s": 10.0, "step_s": 0.0001},
        {"damping_kg_s": -1.0},
    ],
)
def test_bounded_parameters(kwargs):
    with pytest.raises(ValueError):
        trajectory(**kwargs)
