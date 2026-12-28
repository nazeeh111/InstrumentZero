# Follow-up experiment on changing optical readings

The first [study](PROTOCOL.md) exposed failures when the optical path
changed within a trial. This second policy was designed *after* observing
those failures. Only a separate draw can evaluate it. Keep both studies.

## A control the optical sensor can perform

Read zero, high load, zero and half load, followed by the mount gauge,
the spring gauge, the rigid standard and another zero. This costs 54
simulated seconds. The three unloaded readings separate a static shift,
a linear time trend and dependence on the last load in a simple extension
of the [response equation](DIAGNOSIS.md). If the optical path is active,
the mean now includes

$$
d\,t/60+hF_{\rm prev}.
$$

Here $t$ is the simulated acquisition cost before this action, in seconds.
$d$ is total drift in mm per simulated minute, and $h$ is the additional
offset in mm per newton of preceding load. Gauge readings do not include
either term. A standard has zero applied load. A model revision consumes
time and leaves the previous load unchanged.

At zero load the readings start at times 0, 11 and 49 seconds. Their
previous loads are 0, 0.8 and 0 N. Ignoring noise, $b=z_0$,
$d=60(z_{49}-z_0)/49$, and

$$
h=\big[z_{11}-z_0-(11/49)(z_{49}-z_0)\big]/0.8.
$$

This also proves why a drift model alone is insufficient. A reference
immediately after a step may respond to both time and load memory. Once
those offsets are removed, a rigid standard identifies gain, the base
gauge identifies mount compliance and two distinct nonzero loads identify
tangent compliance and curvature. This reasoning assumes the stated
one-step memory model. It does not cover stick-slip, creep with unknown
decay time, optical saturation, force error or an incorrectly timed reset.

The seven-parameter fit uses the same small and broad scales as the
original model for the first five coordinates. Each added coefficient
has a narrow scale of 0.005 in its own units and a broad scale of 0.30
or 0.25 respectively. Their independent prior change probabilities are
0.25 each. The 64-component fit sums all changes of gain, zero, time
or memory into the sensor label. It requires seven independent directions,
checks excess residuals and applies the same 0.65 joint-support threshold.
If curvature support exceeds 0.25, use the remaining budget to revise.
Otherwise buy the repeat with the largest sum of fractional variance
reductions in compliance, drift and memory per second. Missing both
independent channels allows immediate abstention.

## Frozen follow-up plan

- Use a new seed drawn after freezing this protocol, solver and runner.
  Exclude base seeds from the first study. Simulated development checks
  use a separate lower range. The primary outcome is the change in exact
  cause-set accuracy from the prior contrast policy to this complete
  procedure across the six dynamic variants of each background.
- Use 100 apparatus draws each for nominal, specimen and mount backgrounds.
  Cross a static optical change, within-trial drift and previous-load
  memory as three binary factors. Randomize drift magnitude uniformly
  over 0.10 to 0.30 mm and memory magnitude over 0.09 to 0.27 mm/N.
  Draw signs independently with equal probability. Each apparatus shares
  its readings' noise and amplitudes across all eight variants. These are
  new distributions compared with the first, fixed-positive stress test.
- Report the 1,800 dynamic variants separately from 600 static ones. For
  paired differences, average the six dynamic outcomes per apparatus and
  bootstrap 300 whole clusters within the three backgrounds using 10,000
  resamples. Check for a trade-off on 1,100 fresh standard cases across
  the eleven previously studied combinations. These combinations are
  no longer unseen families. The new realizations remain held back.
- Compare the original contrast, fixed, reordered, information-gain and
  independent direct procedures with the new bracket policy. Also score
  the original estimator on the **same bracket readings**, preserving the
  revision decision. This last row is a refit, not a distinct acquisition.
  Keep all [metrics](PROTOCOL.md), failures, readings, and diagnostic
  abstentions. There is no human or physical experiment in this study.
