# Can a force discrepancy identify its cause?

**The two instruments disagree under the fitted clock. The cause stays unresolved.**
In a public nickel microsensor recording, the capacitance logger has no timestamps.
Moving its assumed test clock by just one second changes whether a discrepancy
is flagged. A new experiment needs a shared timing event before and after loading.

From the checkout, with InstrumentZero installed, run

```sh
instrumentzero arena replay --data-dir data --out recorded.json
python -m pytest -q tests/test_arena_recorded.py
```

Choose an unused output path. Compare `recorded.predicted_n` with
`recorded.reference_n` in logger order. This reuses measurements by Dera,
Konopacka and Jarząbek. There is no live acquisition. The spring simulator
and its scores use a different apparatus.

## What the reference establishes

The authors measured a nickel comb microsensor with an AD7746 capacitance
converter and a separate calibrated Megatron Elektronik KM1403 force
transducer. The test withholds later force readings. It does not supply
a second experiment, a stiffness certificate, or verified fault labels.
The same force transducer participates in the earlier calibration. We used
the public archive to design the replay, so blinding applies to what the
prediction code sees, not to the investigators.

The [source notes](../../data/nickel-sensor/README-source.txt) say the authors
aligned the signals using the onset, plateau **and release**. Using that
alignment to assess the release would expose information from the test.
The replay reads only the [596 force rows](../../data/nickel-sensor/force_reference_raw.csv)
and [459 AD7746 codes](../../data/nickel-sensor/capacitance_AD7746_raw_codes.txt)
after checking their original SHA-256 digests. It never loads the published
regression, smoothed curve or full-record time map.

## How to reproduce the comparison

1. Count rows from zero, excluding headers. Subtract the first force reading
   from every force value. Parse the final logger time field as integer
   milliseconds, including entries with fewer than three digits. Convert the
   signed capacitance drop to picofarads using the initial code minus the
   current code, multiplied by $4.096/2^{23}$.
2. Use force rows 0–239 and capacitor codes 0–179 for calibration. Fit each
   channel separately to a flat baseline, a straight rising ramp and a flat
   plateau. Choose the pair of sample knots with least squared error, allowing
   a fitted intercept and positive scale. Each flat section includes at least
   ten samples. The knots span at least ten sample intervals.
3. Map capacitor indices 26 and 153 to force times 4.208 and 23.962 seconds.
   These knots give an estimated clock $t_i = 0.163874 + 0.155543 i$ seconds.
   The period measures an inferred logging cadence. The converter header's
   109.6 ms conversion setting provides no timestamps. Linear interpolation
   at the 238 overlapping force times gives a least-squares calibration
   $\hat F = -0.016139 + 9.745485\,\Delta C$, in newtons with $\Delta C$ in
   picofarads. The replay keeps full precision.
4. Skip force rows 240–319. Freeze the model and predict force at times
   320–419 from unseen capacitances only. The timestamps are available but
   the force values stay hidden until all predictions are fixed. The code
   rejects extrapolation. The 100 comparisons share a time series and
   interpolation points, so they are not 100 independent trials.
5. Compute root mean squared error (RMSE) against the withheld readings.
   A descriptive alarm compares it with three times the training RMSE
   ($3\times 0.057240$ N, or about 0.171719 N). This rule has no calibrated
   false-alarm rate or coverage guarantee.

| Assumption for the test clock | RMSE (N) | Mean prediction minus reference (N) | Alarm |
|---|---:|---:|---|
| Frozen calibration | 0.236070 | +0.231524 | Yes |
| Subtract 1 s from each sensor timestamp | 0.084960 | +0.067845 | No |
| Add 1 s to each sensor timestamp | 0.399530 | +0.396015 | Yes |

The last two rows probe sensitivity to timing. Neither shift is measured,
chosen as a correction, or a bound on clock error. Loading history, a
nonlinear sensor response, reference error, and mechanical changes could
also contribute. The prefix includes historical loads above 3 N, where
the authors report geometric instability. The procedure provides no safe
load recommendation for new hardware.

## A control with two possible explanations

The `injected_data_faults` section changes separate software copies after
calibration. If $b$ is the fitted slope, increasing every test capacitance
drop by $d$ raises the prediction by $bd$. Independently, decreasing the
reference by $bd$ raises the residual by exactly the same amount.

$$
(a+b(\Delta C+d))-F = (a+b\Delta C)-(F-bd).
$$

For $d=0.05$ pF, the corresponding reference offset is about $-0.487274$ N.
Both copies give 0.720275 N RMSE. The residual sequences agree to within
$10^{-12}$ N. A policy given only residuals cannot distinguish these two
edits. Access to the original separate channels or another calibrated
standard changes the question. Neither edit is a physical intervention.

## Sources and scope

- W. J. Dera, H. Konopacka and D. M. Jarząbek, [Mendeley Data v1, Figure 7](https://data.mendeley.com/datasets/syjkdyzmxj/1), DOI 10.17632/syjkdyzmxj.1.
  The authors' files are preserved under [CC BY 4.0](../../data/nickel-sensor/CC-BY-NOTICE.txt).
  The clock fit, test split, predictions and software controls are derivatives.
- The authors' [Precision Engineering article](https://www.ippt.pan.pl/repository/open/o10366.pdf),
  **95** (2025), 251–261, DOI 10.1016/j.precisioneng.2025.05.003,
  sections 2.3, 2.5, 3.1 and 4.2–4.3, describes the reference instrument,
  conversion, loading and high-force limitations.
- [Implementation](../../src/instrumentzero/arena/recorded.py) and
  [tests](../../tests/test_arena_recorded.py). The existing
  [stiffness replay](../REPLAY_VALIDATION.md) uses Figure 8a and asks a
  different question about selecting recorded actuator settings.
