# Evaluation plan for a simulated spring instrument

## Decision and evidence

The task is to infer tangent stiffness in N/m and report the exact set of
changes in a 60-second acquisition budget. The optical channel can mix up
the specimen, the support, the scale and the assumed response law. The
[observation model and decision rules](DIAGNOSIS.md) specify the benchmark.
A score is a utility under this design. It has no standing as a calibration
certificate or as evidence that the same decisions work on a real spring.

**Primary question.** Does diagnostic contrast improve exact-set accuracy
relative to the all-channel fixed schedule on new combinations? Test the
difference with a two-sided conditional exact McNemar test at 5%. Given
the discordant trials, the sharp null makes their independent directions
equiprobable within every stratum. Count wins in either direction, omit
ties from this test and set p to one with no discordances. This tests a
stronger null than zero mean difference across heterogeneous strata. Publish
stratum-level wins and losses and a stratified bootstrap interval for the
mean difference using 10,000 resamples. Also report how often
the stronger information-gain and joint-variance baselines succeed. Report
all comparisons regardless of sign. No winner is required.

## Freeze and split

1. Use development cases only for changes to the policies. The public tutorial
   and development generator expose single changes, nominal operation and
   observational twins. Run 20 new randomized replicates per development
   stratum to check integration. Developer-selected examples are separate.
2. Freeze simulator, policies, scoring, analysis and protocol at a Git
   revision before drawing a fresh final seed. Retain the seed and code
   hashes for replay. A final rerun after publication is reproducibility
   evidence. It is no longer fresh. If a defect requires a change, retain a
   failure record, explain whether it affected predictions and use a fresh
   draw for a materially changed evaluation.
3. In a standard final block use 100 independent cases per stratum. The
   reference strata are nominal, each of four single changes and unresolved.
   The primary held-out block contains every pair, triple and quadruple of
   the four changes, eleven strata absent from development. Each stratum
   receives equal weight within its block. No claim about population
   prevalences follows from this mixture.
4. Keep two matched stress blocks separate. Use 100 cases each for
   fixed-direction loading with a linear spring alone and in combination
   with a specimen, sensor or mount change. Match each case to tangent
   loading on the same specimen with common noise. Report model alarms by
   stiffness and direction. The [integrator](MECHANICS.md) has separate
   numerical checks. An alarm cannot identify geometry. For history tests
   use three backgrounds (nominal, specimen, mount), 100 cases each.
   Cross static offset and gain, a 0.20 mm per minute drift and previous
   load memory of 0.18 mm/N in a paired two-by-two-by-two design. A sensor
   change is present if any of these factors is on. A single seed binds
   all variants for one base apparatus. Use unique seeds across independent
   apparatus draws and disjoint development and final ranges. Keep the
   variants separate when estimating errors. Report residual rejection
   and exact diagnosis separately.
5. All policies start with an empty history. Pair on hidden apparatus and on
   measurement noise indexed by action and occurrence. The only policy
   inputs are released measurements and the currently affordable menu.
   Policy runs in the analysis script use an API boundary within
   trusted code. For outside participants a separate service process
   enforces a narrow message interface. The study organizer and source
   author can inspect the generator. The blinding applies to the policies.
6. Compare six selectors, the same contrast selector with its Hellinger
   term set to zero, and an independent direct-contrast example using a
   different estimator. The latter is an end-to-end control. Include a
   reordering of the fixed purchases for history tests (mount, reference,
   high, high, zero, low, revise, mid, calibrate). Do not attribute an
   effect of the full policy to one acquisition term.
7. End at submission or when no useful action is affordable. Count every
   repeat, scale check and gauge. Model revision uses time but yields no
   measurement. Compare cost used as well as the common cap. Failed or
   invalid trials must be reported and examined before interpreting the
   aggregate. There is no imputation or silent exclusion.

## Metrics and guardrails

- Exact-set accuracy includes all cases. An unanswered identifiable case
  counts as a miss. Report nominal and ambiguous cases separately. The
  absence of both gauges is public and identifies an impossibility case.
  Report this easy abstention check separately from ordinary accuracy.
- Count incorrect diagnoses with reported joint support at least 0.90,
  both per case and per confident decision. Treat support as a working-model
  quantity. It need not be calibrated across generators. Also report conditional
  confidence bins and squared probability loss on non-abstained predictions.
  The thresholded penalty is a utility, not a proper scoring rule.
- Report how many eligible trials yielded estimates. Compute relative root
  mean square error, mean absolute relative error, coverage and mean relative
  interval width only for estimates with intervals. Report coverage among
  all eligible trials as well, counting absent intervals as failures to
  cover. No stiffness is scored on observational twins.
- The primary parameter target is latent stiffness in simulation. Check
  agreement separately against the private noisy tangent fixture. Never
  use this readout for policy decisions. Distinguish this simulated check
  from the actual archived reference force in the [sensor replay](RECORDED.md).
- Report mean seconds charged, mean number of readings, mean number of
  revisions, abstention rate and utility. Provide paired 95% intervals by
  resampling complete case rows within stratum, keeping paired policies
  together. Treat comparisons beyond the primary question as descriptive.
- Retain the exact choices and readings for reconstruction. Check
  optical-only procedures for refusal, test twin equality on identical
  noise, and rerun a participant through a fresh simulated reset.
  Device availability, real-time costs, operator agreement and human
  uptake require separate observation.

## Future physical checks

No physical apparatus, operator pilot or independent lab is available.
Before enabling supervised records, a local operator and an independent
checker must establish a reviewed elastic force and travel range, provide
actual uncertainties and approve the protocol. The simulation's 0.8 N
setting is not permission to load equipment. Reject the entire menu if
any setting is outside the approved range.

Use a low-force torsion fixture with documented arm length and pivot,
a calibrated force source and direction measurement, a specimen-relative
angular encoder, a separate base displacement indicator and a fixed
optical scale with a rigid standard in the measurement plane. Keep the
support and angle channels independent of the optical scale. Measure a
small-angle reference with a separately calibrated torque and angle
fixture before and after each intervention block. Record common triggers,
reference uncertainty and any shared calibration errors. A reviewer
checks alignment, zero return, friction, spring nonlinearity, repeatability,
temperature, safe travel, and whether force direction follows the tangent.

Check that the optical conversion measures arc length. At 10 mm arc
on a 40 mm arm the projection is only 9.896 mm. Change or measure force
direction independently before attributing any curvature to geometry.

Use distinct specimen codes for development and final evaluation. A checker
randomizes actual changes and combinations, records the private intervention
log, and verifies independent reference measurements. The participant sees
only the offered menu and released readings. Randomize policy order within
blocks, restore the reference fixture between sessions, check empty, span
and return readings, and recheck the reference at the end. Reject a
bracket that fails the preregistered drift or carryover bound. Keep failures.
A second operator must assemble the fixture independently and repeat
representative nominal, mount, scale, curvature, specimen and unresolved
cases. Preserve their measurements, costs, excluded blocks and discrepancies.
A software-injected fault on an archived copy never counts as an intervention.
