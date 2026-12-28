# Can the instrument distinguish time drift from load memory?

The [signed follow-up](BRACKET.md) counted exact sets of public causes. In
the dynamic subset, every target included the sensor label. That comparison
cannot by itself show whether the instrument recognized a time trend, the
effect of the previous load, or simply any sensor anomaly. This separate,
prospectively specified simulation tests the two mechanisms independently.
No model, threshold or policy fitting occurs in this check.

## Locked questions

1. Does the [bracket estimator](../../src/instrumentzero/arena/bracket.py)
   distinguish linear drift over simulated acquisition time from its absence?
2. Does it distinguish an additive offset proportional to the preceding load
   from its absence?

The primary metric for each binary question is balanced accuracy at a
predefined marginal posterior threshold of 0.5. Report sensitivity and
specificity, the joint four-class accuracy, and the Brier score for each
probability. Include every trial even if the four-cause estimator abstains.
A binary mechanism output is distinct from a public diagnosis. An
always-positive response has balanced accuracy 0.5. No single public label
can answer either question.

## Design

Draw a new master seed after committing this file, runner and generator.
Exclude base seeds from both prior evaluation plans. Within each of eight
backgrounds draw 50 independent simulated apparatuses. The backgrounds
cross the presence or absence of a specimen change, extra mount compliance
and quadratic curvature. For every apparatus switch each of three optical
effects off and on in all eight combinations.

- **Static shift.** Change optical gain and offset using the original
  development ranges, independently of the other parameters.
- **Drift.** Choose either sign with equal probability and a uniform
  magnitude from 0.05 to 0.35 mm per simulated minute.
- **Load memory.** Independently choose either sign and a uniform magnitude
  from 0.045 to 0.315 mm/N of preceding load.

This gives 400 independent base draws and 3,200 variants. For each binary
target there are 1,600 positives and 1,600 negatives, including cases where
another optical effect is present. All variants have both gauges available.
Use identical noise by action and occurrence within apparatus. Start with
empty histories, admit only affordable settings and use the frozen bracket
policy with the same 60-second budget. The procedure can stop for excess
residuals at 54 seconds if no revision is selected. No extra measurement
is appended after a stop. Compute a stratified 95% bootstrap interval
with 10,000 resamples of entire apparatuses within each background.

## Independent numerical comparison

On the same released zero readings at times 0, 11 and 49 seconds, apply
the [unloaded contrasts](BRACKET.md). Call each effect present when its
absolute estimated coefficient exceeds 1.96 times its assumed noise
standard deviation. For per-reading standard deviation $\sigma=0.04$ mm,
these standard deviations are

$$
s_d=\sqrt{2}\,\sigma\,60/49,\qquad
s_h=\sigma\sqrt{1+(1-11/49)^2+(11/49)^2}/0.8.
$$

This control ignores loaded observations. It has no access to the
simulator parameters. Both procedures share the protocol's zero readings,
so they are paired. The mechanism and amplitude families are known to the
study designer. Recovery of these effects does not validate a real sensor
or a different history law.

## Service use

The mixed simulator samples the same optical switches without disclosing
which were enabled. It also admits missing-gauge twins with probability
1/9. Development uses only nominal and single mechanical backgrounds.
Final tickets can use all eight. These service sessions are separate from
the balanced evaluation. The simulator's seed is private in a final
session until the operator releases the closed audit.
