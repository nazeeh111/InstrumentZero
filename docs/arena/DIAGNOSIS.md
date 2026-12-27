# What changed in the spring rig?

A softer spring and a moving base can give **exactly the same optical readings**.
A fourth load cannot fix that ambiguity. An independent measurement of the
base can. Choose which evidence to buy within 60 simulated seconds.

This is a simulation with a separate [archived sensor check](RECORDED.md).
There is no live endpoint or hardware calibration behind the examples.

## Try the public case

From the repository root after installation, run

~~~sh
instrumentzero arena run --seed 42 --policy contrast
instrumentzero arena run --seed 42 --policy fixed
instrumentzero arena run --seed 42 --kind rattle
instrumentzero arena mechanics --trajectory --out trajectory.json
instrumentzero arena replay --data-dir data --out recorded.json
~~~

Each output path must be new. The first three commands print the observations,
the estimate and the simulated answer key. Seed 42 in the standard development
set is a tutorial about a moving base. Look for which measurement breaks the
tie and how much budget it consumes.

## Apparatus and observables

A torsional spring turns a 40 mm lever in a horizontal plane. Its equivalent
small-angle tip stiffness is $k=1000/C$ N/m, where $C$ is arc compliance in
mm/N. Nominally $C=12.5$ and $k=80$. The mount adds $M=1$ mm/N. The optical
channel reports the sum of arc travel and mount displacement, in millimetres.
The optical origin $b$ and gain $g$ are shared across the session. Under the
working family, with $F$ in newtons,

$$
s(F)=CF+QF^2,\qquad y(F)=b+g[s(F)+MF]+\epsilon.
$$

Here $Q$ (mm/N²) represents departure from the linear law. It does not
identify a physical cause of curvature. A separate [RATTLE simulator](MECHANICS.md)
changes the **direction of the force** while keeping the spring linear. Its
response falls outside the quadratic family. Another stress case adds
$0.18F_{\rm previous}+0.20t/60$ mm to optical and standard readings, where
$t$ is cumulative cost in seconds. A static model may confidently misdiagnose
history dependence.

| Action | Ideal reading in mm | Noise SD in mm | Cost in s |
|---|---|---:|---:|
| zero, low, mid, high | Optical channel at 0, 0.2, 0.4, 0.8 N | 0.040 | 5, 5, 5, 6 |
| calibrate | $b+10g$ on a rigid standard | 0.030 | 8 |
| mount | $0.8M$ on a separate base gauge | 0.025 | 9 |
| reference | $s(0.8)$ relative to the pivot | 0.035 | 11 |
| revise | Refit allowing appreciable curvature | No observation | 4 |

Each acquisition contains four simulated readings with independent Gaussian
noise. The table gives the standard deviation of their mean. Force settings
are exact. Different policies receive the same noise for the same action
and occurrence in a paired case. Only the clock and history change with the
sequence. Costs, loads and noise are design assumptions. None is a hardware
rating or a measured service time.

## Which explanations can be separated?

Three distinct optical loads estimate the offset, aggregate slope $g(C+M)$
and curvature $gQ$. The standard and zero identify gain. A base gauge then
isolates $M$. A pivot-relative gauge can replace the base gauge when
curvature is known. Both gauges together give a redundant check. Repeating
a row can reduce noise but cannot add an independent direction.

For any $d$ the replacements $C\mapsto C+d$ and $M\mapsto M-d$ leave
every optical and standard response unchanged. With both differential
gauges missing, even adaptive policies see the same history distribution
in the worlds $(C,M)=(14,1)$ and $(12.5,2.5)$. Inductively, the next
action has the same distribution given the same history, and its two
response laws agree. The operational answer for these twins is **unresolved**.
The test suite compares their raw readings and all six policies.

The challenge conservatively requires five independent local parameter
directions before reporting specimen stiffness. Full rank is necessary for
this rule. It cannot certify that the noise or the physics is right.

## Inference and decisions

The [estimator](../../src/instrumentzero/arena/inference.py) compares 16
subsets of specimen, sensor, mount and model changes. Each cause independently
has prior probability 0.32. Small and broad Gaussian scales represent
baseline scatter and a change. The sensor flag controls offset and gain
together. Prior means in the order $b,C,M,Q,g$ are $(0,12.5,1,0,1)$.
The corresponding narrow scales are $(0.012,0.045,0.024,0.025,0.0015)$
and broad scales are $(0.22,2.2,1.7,2.8,0.085)$ in the units above.

Five Gauss–Newton linearizations give approximate Gaussian components and
local evidence weights. Data enter once, with shared nuisance parameters.
The unrestricted bank screens for curvature. Before revision only
small-curvature components contribute to a reported stiffness. If the
marginal probability of a model change reaches 0.5, revision is required.
After revision all components contribute. We invert the compliance median
and central 95% quantiles, reversing interval endpoints. The interval is
conditional on the assumed model and can undercover in new regimes.

Return unresolved for insufficient rank, a failed residual check, unsupported
curvature, a compliance interval reaching zero or joint support below 0.65.
The residual check compares the broadest fit to a chi-squared upper-tail
threshold of 0.001 with observations minus rank degrees of freedom, when
positive. It is a guard with no calibrated sequential false-alarm guarantee.
Individual cause probabilities can sum to more than one because changes can coexist.

## Equal-budget selectors

The [policies](../../src/instrumentzero/arena/policies.py) share the same
diagnostic estimator. Only acquisition differs.

| ID | Procedure |
|---|---|
| contrast | Start with zero, half and full load. Prefer new independent directions, separation of predictions and compliance precision per second. |
| fixed | Use all channels, revise and repeat the high endpoint if affordable. |
| information | Maximize Gaussian information about the five parameters per second. |
| target_joint | Minimize specimen compliance variance per second under the joint model. |
| target | Apply InstrumentZero's original target-variance calculation to its original two-coordinate optical model on this grid. |
| endpoints | Alternate unloaded and fully loaded optical observations. |

For contrast, let $w_i$ be a model weight, $d_{ij}$ the number of disputed
causes, and $H^2_{ij}(a)$ the squared Hellinger distance between the two
one-step Gaussian predictive distributions. The score is

$$
\frac{2\mathbf{1}_{\rm rank\ gain} + \sum_{ij} w_i w_j d_{ij} H^2_{ij}(a)
+0.18\,\Delta V_C(a)/V_C}{t_a}.
$$

$\Delta V_C/V_C$ is the fractional gain from the existing
[design engine](../../src/instrumentzero/design.py), using the local
Jacobian and mixture covariance. The weights are heuristic. The three
joint adaptive policies choose revision if affordable once rank is at least
four and model-change probability exceeds 0.45. The optical-only procedures
cannot determine specimen stiffness in this challenge. The full-channel
fixed and joint adaptive procedures are the substantive comparisons.

## Checking an answer

The [scorer](../../src/instrumentzero/arena/scoring.py) uses the simulator's
latent tangent stiffness. A separate simulated readout on a tangent fixture
uses fresh noise, no optical sensor, a private offset and loads 0, 0.2, 0.4 N.
Its forward derivative $(-3s_0+4s_1-s_2)/0.4$ cancels a constant offset
and a quadratic term. It checks the simulated parameter independently of
the policy observations. Both channels share simulated physics. Only the
[recorded replay](RECORDED.md) uses an actual separate transducer.

For identifiable cases the score awards 70 points for the exact cause set,
up to 20 for point accuracy and up to 10 for a narrow interval covering
the target. Relative error loses the point credit linearly by 10%. Relative
interval width plus 40 times the relative distance of the target outside
the interval loses interval credit linearly by 40%. An incorrect cause
with support at least 0.90 loses another 20 points, floored at zero.
On observational twins, abstaining with no stiffness earns 100 and any
specific answer earns zero. Cost is a constraint and is reported separately.
Always read the component metrics alongside this deliberately chosen utility.
