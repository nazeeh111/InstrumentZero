# When a straight force makes a curved response

**A linear spring can look nonlinear.** In this simulation, a fixed-direction
0.8 N force turns a 40 mm arm through **9.707 mm** of arc. Assuming that the
force follows the arm predicts 10 mm. Misreading the shorter travel as a change
in stiffness would give 82.41 N/m for an unchanged 80 N/m spring.

[Simulator](../../src/instrumentzero/arena/mechanics.py) · [Checks](../../tests/test_arena_mechanics.py) · [RATTLE paper](https://doi.org/10.1016/0021-9991%2883%2990014-1)

## A measurement that exposes the difference

Apply three simulated loads from rest and read the arc length at one second.
The mount is fixed and the simulated readout is noiseless in this example.

| Force (N) | Force follows the tangent (mm) | Fixed lab direction (mm) |
|---:|---:|---:|
| 0 | 0 | 0 |
| 0.4 | 5 | 4.961585 |
| 0.8 | 10 | 9.706987 |

Subtract twice the middle reading from the sum of the endpoints. This
**second difference** is zero for every straight line and −0.216182 mm for
the fixed-direction response. Any constant offset and any extra mount motion
proportional to force cancel. A constant gain multiplies the contrast. For
three independent readings with common standard deviation $\sigma$, the
contrast has standard deviation $\sqrt{6}\,\sigma$. Correlated drift or
carryover requires a different noise model.

A nonzero contrast challenges a linear response. Geometry, nonlinear
compliance, load-dependent sensor response and an unstable mount can all
produce curvature. An extra observation of the force direction or a controlled
change in how the load is applied would help distinguish those explanations.
This example alone cannot decide between them.

## Mechanical model

A point mass $m=0.020$ kg sits at the end of a massless rigid arm of length
$L=0.040$ m. It moves in a horizontal plane, starting at $(L,0)$ at rest.
The hub has a linear torsional spring of stiffness $k L^2$, where $k$ is
the small-angle tip stiffness in N/m. A constant force $F$ points along the
laboratory $+y$ axis. The viscous force opposes tip motion with coefficient
$c=1.2$ kg/s. An ideal encoder reads signed arc length $s=L\theta$ in metres,
where $\theta$ is the rotation in radians. The lab-axis projection
$y=L\sin\theta$ is a different observable.

$$
mL^2\ddot\theta + cL^2\dot\theta + kL^2\theta = FL\cos\theta.
$$

At equilibrium the tip sees only $F\cos\theta$ along the tangent.
Solving $ks=F\cos(s/L)$ gives the static check. For $F>0$ there is one
root in $[0,\pi L/2]$ since the left side increases and the right side
decreases there. With a force that follows the tangent, the same spring
would give $s=F/k$. The small-load expansion accounts for the growing
discrepancy as the excitation rises.

$$
s = \frac{F}{k} - \frac{1}{2L^2}\left(\frac{F}{k}\right)^3
+ O\left(\frac{(F/k)^5}{L^4}\right).
$$

## What the simulation actually integrates

The implementation uses [Andersen's RATTLE method](https://doi.org/10.1016/0021-9991%2883%2990014-1)
in Cartesian coordinates. It solves the position constraint on the circle
and the velocity constraint in its tangent space. Linear drag is integrated
exactly for half a step on each side of the conservative update.

1. Multiply velocity by $\exp[-ch/(2m)]$ and apply a half step of the
   Cartesian force $(k\theta y, F-k\theta x)$ to obtain velocity $u$.
2. Let $n$ be the old unit radius and $t$ its counterclockwise unit tangent.
   The radial constraint impulse leaves $b=h\,t\cdot u$ unchanged.
   Choose the near intersection with the circle,
   $q'=\sqrt{L^2-b^2}\,n+bt$. Reject $|b|\ge L$.
3. Start from the chord velocity $(q'-q)/h$, apply the remaining half kick
   at the new position, remove its radial component along $q'$ and finish
   the drag half step.

The benchmark uses the last integrated position. The static root and an
independent angular integration are reserved for numerical verification.

## Reproduce the numerical checks

With the project installed, run these commands from the checkout.

```sh
python -c 'import json; from instrumentzero.arena.mechanics import verify; print(json.dumps(verify(), indent=2))'
python -m pytest -q tests/test_arena_mechanics.py
```

For the 0.8 N step above, the angular reference uses SciPy
[DOP853](https://docs.scipy.org/doc/scipy/reference/generated/scipy.integrate.solve_ivp.html)
with relative tolerance $10^{-12}$ and absolute tolerance $10^{-14}$.
Errors below are the largest absolute arc differences at the RATTLE sample
times over one simulated second. The observed order is the base-two
logarithm of the ratio of successive errors.

| Step (ms) | Maximum arc difference (mm) | Observed order |
|---:|---:|---:|
| 2 | 0.027349 | — |
| 1 | 0.006839 | 2.000 |
| 0.5 | 0.001709 | 2.000 |
| 0.25 | 0.000427 | 2.000 |

At the 1 ms default step the one-second position agrees with the
[bracketed equilibrium root](https://docs.scipy.org/doc/scipy/reference/generated/scipy.optimize.brentq.html)
to within $10^{-8}$ mm. Radius and radial-speed errors stay below
$10^{-15}$ m and $10^{-14}$ m/s respectively. With drag switched off,
the largest absolute change in total energy over one second is about
$4.19\times 10^{-6}$ J, or 0.105% of the energy scale $F^2/(2k)$.
The energy includes the potential $-Fy$ of the applied force. The initial
total energy is zero, so it cannot serve as a denominator.

## Interface and limits

```python
from instrumentzero.arena.mechanics import settled_mm, trajectory

print(settled_mm(80.0, 0.8))
run = trajectory(stiffness_n_m=80.0, force_n=0.8)
print(run["samples"][50])  # 50 ms at the default 1 ms step
```

Each call starts at rest. The reported arc excludes mount motion, sensor
effects and history between calls. The default settled readout requires
both a final speed at or below $10^{-8}$ m/s and an absolute static force residual
at or below $10^{-8}$ N. It raises an error on failure. A custom trajectory can
end mid-transient.

The computational domain is 25–250 N/m and 0–0.8 N. Custom trajectories
accept drag from 0 to 3 kg/s, steps from 0.05 to 4 ms, and integer numbers
of steps up to 20,000 within 10 s. The convergence table covers the stated
nominal case. The numerical checks compare different solutions of the same
ideal mechanics. They provide no hardware limits, independent physical
calibration or experimental evidence of a material change.
