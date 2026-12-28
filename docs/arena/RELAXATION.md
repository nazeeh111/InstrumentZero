# When does load history look like clock drift?

A simulated spring remains unchanged. The optical sensor keeps responding
to earlier loads, even after the last force returns to zero. An analyst
who models only one previous load may mistake that response for a trend
over time. This fourth study tests that failure prospectively. It follows
the [balanced one-step test](SPECIFICITY.md). Its laws are synthetic.

## Primary comparison

Use the existing bracket procedure. Among trials with memory present and
**no clock drift**, compare the fraction of drift probabilities at least
0.5 under a 12 s exponential response with the same fraction when earlier
pulses are erased. Subtract the second rate from the first. Keep all
trials, including public abstentions. Both scenarios use a 12 s time
constant for the most recent pulse. This comparison changes what remains
from older pulses, holding the effect of the latest exposure fixed.
A positive difference indicates excess false drift calls under this law.

## Simulated carryover

At the start of a reading, the additive memory term in mm is $h x$.
A load $F$ N held for the charged duration $u$ s updates the state
after the reading according to

$$
x' = e^{-u/\tau} x + F\,\frac{1-e^{-u/\tau}}{1-e^{-6/\tau}}.
$$

The initial state is zero. This is the exact step response of a first
order linear system with a chosen gain. One isolated six-second pulse
leaves $x'=F$ at every time constant. Longer loads can leave a larger
response. The normalization holds the six-second pulse fixed, without
claiming a common steady-state gain. Both gauges load the apparatus,
but only optics and the standard show the memory offset. The standard
is unloaded. Revision time and unused gaps allow decay. Charged time,
including time spent on a gauge, is the simulated exposure duration.
Force is constant within a step, and all observations use the starting
state. A real setup needs its own recorded exposure times.

| Law | Update |
| --- | --- |
| none | Memory coefficient is zero |
| previous | Use the preceding measured load as in the earlier study |
| duration | At 12 s, remove the inherited term for every new measurement |
| persistent | Use the full recurrence at 12 s |
| two_rates | Average two full states with 2 and 30 s time constants |

The simulator [sums past pulses](../../src/instrumentzero/arena/conditions.py)
directly. The policy [integrates the recurrence](../../src/instrumentzero/arena/kernel.py)
from the public action times. Their code paths are independent. No
decay time or law label reaches a decision. In the first bracket sequence,
the 11 s unloaded measurement follows the same six-second pulse under
all four memory laws. The later 49 s unloaded reading follows a standard.
A nonzero state can survive the standard only when older loads matter.

## Four procedures on the same action budget

The [original bracket](BRACKET.md) takes zero, full, zero, half, mount
gauge, spring gauge, standard and zero. An alternative order takes zero,
mount, spring, standard, half, zero, zero and full. Both cost 54 s and
have the same multiset of actions. The existing rule buys revision if
curvature support exceeds 0.25. Otherwise it stops on excess residuals
or spends at most 6 s on an affordable optical measurement, including
the possibility of a first low load.

The alternate order comes from [exhaustive design](../../scripts/design_order.py)
without case outcomes. For each of the 2,520 permutations after an initial
zero, whiten the nominal static Jacobian by readout noise and project
the two history columns out of that static column space. Scale them by
0.20 mm/min and 0.18 mm/N. Rank schedules by the smallest eigenvalue of
the resulting two-column information matrix, taking the worst over the
five assumed laws below. The score measures the weakest locally visible
direction. It is a design criterion with no guaranteed accuracy gain.
Break ties to ten decimals by lexicographic order.

The [decay estimator](../../src/instrumentzero/arena/decay.py) gives equal
prior weight to the one-step law and four exponential laws at 4, 8, 18
and 36 s. Each law uses the same 64 components, scales and five
linearizations as the original bracket. Normalize evidence over all
320 components. Sum weights before calling a cause. Require rank seven
for every assumed law and reject on excess residuals if every broad
model fails its check. Mix the retained compliance distributions before
inverting the interval. For a last load, rank the fractional variance
reductions in compliance, drift and memory per second using the joint
mixture covariance with the predicted reading. The first two test laws
are controls. The remaining three lie outside this discrete model bank.

| Procedure | Order | Inference and last action |
| --- | --- | --- |
| bracket | Original | One-step |
| order_only | Alternate | One-step |
| fit_only | Original | Average over laws |
| decay | Alternate | Average over laws |

## Draw and analysis

Freeze the code, plan and prior study inputs before drawing the final
seed. Use 20 independent apparatuses within each of eight backgrounds
from the [previous design](SPECIFICITY.md), crossing specimen, mount
and curvature. Exclude all prior final base seeds. For each apparatus
cross a static sensor change, a nonzero clock trend and the five laws.
Use the earlier signed amplitudes, noise by action and occurrence,
common apparatus and independent simulated reference. The separate
development run uses one base draw for each of the four eligible single
or nominal mechanical backgrounds in a disjoint seed range. The first
development dry run tried to use combination backgrounds and stopped when
the generator refused the request. It contributed no final evidence. Investigators can see the design and the generator. The
policy only sees observations and the affordable menu.

This yields 160 apparatuses, 3,200 variants and 12,800 procedure runs.
For each law there are 320 positives and 320 negatives for drift. Count
false detections and sensitivity, load-memory calls, joint binary
accuracy, squared probability error and the [public diagnostic
metrics](PROTOCOL.md), including conditional and all-eligible interval
coverage and cost. All probabilities use the 0.5 marginal decision
threshold for the mechanism tests. Only the primary difference above
is confirmatory within this study design. Report other procedures,
two-rate responses and balanced true-drift and stable controls as
descriptive checks. For each paired difference average within apparatus,
then bootstrap 10,000 whole-apparatus resamples within backgrounds and
report percentile intervals. Preserve failures and the original draw.
