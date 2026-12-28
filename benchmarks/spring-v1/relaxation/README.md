# Does load memory look like sensor drift?

A rigid standard checks optical gain, but moving it into place may not
erase the effects of the last few loads. If the instrument still remembers
those loads, a later zero can look like a change over time.

The [published design](../../../docs/arena/RELAXATION.md) compares
**3,200 simulated variants of 160 apparatuses** across four procedures.
All use a 60-second cap. The word “clock” in the design denotes a trend
in optical displacement per unit of simulated time. The timestamps are
exact. No clock-frequency error or physical sensor is involved.

[Raw readings](observations.jsonl.gz) · [Results](results.json) · [Seed and source hashes](plan.json) · [Checksums](manifest.json)

## Main test

With the original bracket policy and zero true drift, first let the
optical offset depend on the force and duration of just the most recent
exposure. The policy called drift **11 times in 320**. Next let earlier
loads contribute through a 12 s exponential response, keeping the last
pulse's contribution the same. The policy now called drift **269 times
in 320**. The paired increase was **80.63 percentage points**, with a 95%
stratified cluster bootstrap interval of 75.31 to 85.63 points.

The control and persistence runs share the apparatus, the effect scale
and the readout noise by action and occurrence. A six-second pulse from
rest has the same immediate effect across laws. Longer pulses can have
different effects. This design tests a specific history assumption.

## What if you change the order or fit?

<picture>
  <source media="(max-width: 600px)" srcset="../../../docs/arena/assets/memory-mobile.png">
  <img src="../../../docs/arena/assets/memory.png" width="960" alt="With 12-second load memory, the original procedure made 269 false drift calls and detected 223 true trends. The combined procedure made 13 false calls and detected 146 true trends. Each count is out of 320.">
</picture>

Each procedure gets the same first eight purchases. The order changes
which earlier forces can still affect a reading. After those purchases,
the estimate determines whether to revise the model, add an optical
load or stop. These are comparisons of full procedures. All comparisons
besides the main test are descriptive.

| 12 s response | False alarms / 320 | True detections / 320 | Both effects called correctly / 640 | Public diagnosis correct / 640 |
| --- | ---: | ---: | ---: | ---: |
| Original bracket | 269 | 223 | 188 | 538 |
| Change the order only | 110 | 204 | 326 | 388 |
| Average over history laws only | 46 | 83 | 285 | 607 |
| Combine both changes | 13 | 146 | 372 | 604 |

“Both effects” means answering both binary questions about drift and
memory correctly. With the combined changes, balanced drift accuracy
rose from 42.81% to 70.78%. The procedure also missed 174 of the 320
actual trends. On the original one-step response, the combined policy
got both calls right on only 338/640 cases against 415/640 for bracket.
No procedure wins on every endpoint.

| 12 s response | Wrong / confident | Covered / issued intervals | Relative stiffness RMSE | Mean simulated s |
| --- | ---: | ---: | ---: | ---: |
| Original bracket | 0 / 424 | 573 / 602 | 1.41% | 58.43 |
| Change the order only | 49 / 360 | 460 / 595 | 3.81% | 58.34 |
| Average over history laws only | 0 / 518 | 627 / 638 | 0.90% | 58.49 |
| Combine both changes | 0 / 497 | 621 / 640 | 1.28% | 58.49 |

The confidence threshold of 0.90 applies to the submitted **public cause
set**. A sensor label can be correct even when the drift call is wrong.
Mechanism tests use marginal probabilities at 0.5 on *all* cases, including
abstentions. Stiffness RMSE is the square root of mean squared relative
error among estimates. All 640 cases per law are eligible for estimation.

## A check on the three zero readings

The [paper](../../../paper/load-memory/load-memory.pdf) shows how a persistent
response with no drift can imitate drift in three zero readings. The full
sequence adds a test using both gauges and the standard. Under the stated
law its noiseless sign tells the direction of the residual load effect.

In an [exploratory analysis](witness.json) after release, the sign
agreed with the programmed direction in 518/640 persistent cases and
318/640 one-step cases. The duration control also gave 492/640. This
distinguishes a failure of the one-step prediction from evidence that
uniquely identifies the cause. Of 269 false drift calls, 229 still had
the correct public label, 39 were unresolved and one had an incorrect
label. The last purchase or stop changed between conditions in 70/320
primary pairs. The reported difference includes this adaptation.

## Reproduce the test

Run these commands from the repository root with Python 3.11+.
The first checks file hashes, independently integrates the held loads,
reconstructs each raw sample from its noise stream and recomputes the
counts and errors without importing the simulation or policy code.
It also prints the noiseless calculation behind the three-zero example.
The second checks the exploratory counts.

```sh
python scripts/check_relaxation.py
python scripts/history_witness.py --check benchmarks/spring-v1/relaxation/witness.json
```

With the package installed, regenerate the **2,520 candidate orders**
and the original decisions. Use single-threaded linear algebra to avoid
thread overhead on the small matrices.

```sh
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
python scripts/design_order.py
python scripts/relaxation_study.py --verify benchmarks/spring-v1/relaxation --rerun
```

Omitting `--rerun` still reconstructs the design, simulated observations,
references and summary. The research output uses the method frozen at
[9dc9dee](https://github.com/nazeeh111/InstrumentZero/commit/9dc9dee0ac0d72903eab9a28ea88fed4fe8b7bda).
An earlier development attempt requested combination backgrounds that
were unavailable in that phase and stopped. After limiting development
to nominal and single mechanical backgrounds, 320 development procedure
runs completed. The fresh final run includes all 12,800 scheduled runs.

The [fourth study runner](../../../scripts/relaxation_study.py) stores
one JSON line per variant. The `steps` of each outcome index shared raw
`readings` in acquisition order. `case` and `reference` belong to the
evaluator. A controller sees released readings and available actions.
The study authors know the generator. Published seeds are for replay.

To recreate both figures with the development extras, choose a fresh
output directory and run `python scripts/plot_memory.py --output outputs/memory-figures`.
