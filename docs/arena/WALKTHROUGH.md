# Would you replace this spring?

A simulated spring has a nominal stiffness of **80 N/m**. You read 0.101 mm
unloaded and 11.561 mm at 0.8 N. If the spring accounts for the whole
difference, dividing force by displacement gives **69.80 N/m**.
That is about 13% below nominal.

**You have 49 simulated seconds left.** Do you trust the reading, try
another load or check the instrument? Follow the recorded decisions of the
[bracket policy](BRACKET.md) on a hidden simulation. Each section reveals
the next observations. You can read the whole trial here without installing
anything.

<details>
<summary><strong>11 → 21 s · Check zero again and halve the load</strong></summary>

| Step | Force | Optical mean | Time charged |
| --- | ---: | ---: | ---: |
| 3 | 0 N | 0.110 mm | 5 s |
| 4 | 0.4 N | 6.218 mm | 5 s |

The second zero changed by just 0.009 mm, smaller than the assumed
0.040 mm standard deviation of a single optical mean. That still leaves
a slow change possible.

For a stationary linear response, the midpoint would be the average of
the two endpoints. Using the first zero gives 5.831 mm. The actual
midpoint is **0.387 mm above that line**. Something in the setup calls
the straight-line model into question. The policy cannot yet say which
part.

</details>

<details>
<summary><strong>21 → 41 s · Measure the two moving parts separately</strong></summary>

| Step | Independent channel at 0.8 N | Mean | Time charged |
| --- | --- | ---: | ---: |
| 5 | Base displacement | 1.993 mm | 9 s |
| 6 | Spring displacement relative to the base | 8.879 mm | 11 s |

The support alone moves nearly 2 mm. The nominal support would move
0.8 mm at this load. This difference is large relative to the 0.025 mm
uncertainty of a base reading.

Dividing 0.8 N by just the spring gauge reading gives **90.10 N/m**.
That puts the spring on the *other* side of nominal. This second shortcut
also assumes a straight line. With curvature, full-load travel does not
give the initial slope.

</details>

<details>
<summary><strong>41 → 54 s · Inspect the scale and late zero</strong></summary>

| Step | Optical check | Mean | Time charged |
| --- | --- | ---: | ---: |
| 7 | Rigid 10 mm standard | 10.835 mm | 8 s |
| 8 | Zero after the standard | 0.192 mm | 5 s |

The scale and origin have both come into question. Comparing unloaded
readings taken at 0 and 49 seconds gives a trend estimate of
**+0.112 mm per simulated minute** under the one-step memory law.
The seven independent directions required by the fit are now covered.
The model still needs revision before it can report stiffness.

Six seconds remain. A full-load repeat costs six. Allowing curvature
costs four. The inferred probability of a model change exceeds the
0.25 threshold for revision.

</details>

<details>
<summary><strong>54 → 58 s · Revise, submit and reveal the answer</strong></summary>

The policy spends four seconds fitting the curved spring response.
The revision adds no reading. The remaining two seconds cannot buy
another measurement.

| Check | Result |
| --- | --- |
| Submitted cause set | Sensor + mount + model |
| Hidden cause set | Sensor + mount + model |
| Estimate | **79.94 N/m** |
| Central 95% interval under the model | 78.75 to 80.54 N/m |
| Separate noisy simulated fixture | 80.11 N/m |
| Hidden tangent stiffness used for scoring | 80.31 N/m |
| Points | 98.527452 out of 100 |

The spring's initial slope stayed near nominal. The programmed changes
were a moving base, an optical offset and gain change, a time trend
and a curved response. Both single-load shortcuts gave misleading answers.

The information-gain policy also diagnosed all three public causes.
It earned 98.709978 points in 59 seconds. The fixed policy earned
98.155316 points in 59 seconds. One case cannot establish which is
better. See the [full comparisons](../../benchmarks/spring-v1).

</details>

## Check the record

The [closed trial](../../examples/arena/closed-trial.json) includes
four raw samples per reading, operator timestamps, simulated time charges
and the withheld gauge. The [matched report](../../examples/arena/grade.json)
scores eight built-ins on the same simulation. The case was hidden from the
policy until submission and has since been published.

```sh
python examples/arena/blind_trial.py --replay examples/arena/closed-trial.json
instrumentzero arena grade --roster examples/arena/roster.json examples/arena/closed-trial.json --check examples/arena/grade.json
```

[Run your own trial](../../README.md#run-the-lab) · [Write a policy](CLIENT.md) · [How the scoring works](DIAGNOSIS.md)
