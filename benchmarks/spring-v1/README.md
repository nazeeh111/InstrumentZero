# Spring measurements and policy comparisons

Each simulation starts with a hidden spring, a moving support and an optical
readout. A policy can spend up to 60 simulated seconds on measurements and
model revision. A successful diagnosis names the **entire set** of changes.
The deliberately indistinguishable cases require an unresolved answer.

[Task and decision rules](../../docs/arena/DIAGNOSIS.md) · [Client](../../docs/arena/CLIENT.md) · [Review a real recording](../../docs/arena/RECORDED.md)

## Check the numbers

From the repository root, the first check uses only Python 3.11+ and its
standard library. It does not fit a model. It checks file and method hashes,
reconstructs labels from hidden parameters, checks individual raw means,
the private gauge and the clock, counts decisions and coverage, and
rebuilds the mechanism confusion tables. It also verifies the recovery
record and checks for reused base seeds across completed studies.

```sh
python scripts/check_spring.py
```

For a slower replay, install the project and run the following commands.
The first two re-run selection as well as the observations. The next two
reproduce the follow-up and the balanced mechanism study. The supplement
checks paired contrasts from stored decisions.

```sh
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
python scripts/arena_study.py --verify benchmarks/spring-v1/development --rerun
python scripts/arena_study.py --verify benchmarks/spring-v1/final --rerun
python scripts/bracket_study.py --verify benchmarks/spring-v1/drift
python scripts/optical_specificity.py --verify benchmarks/spring-v1/mechanisms
python scripts/arena_supplement.py --check benchmarks/spring-v1/paired-supplement.json
instrumentzero arena verify benchmarks/spring-v1/recorded.json --data-dir data
instrumentzero arena mechanics
```

The published runs used Python 3.12.13, NumPy 2.3.5 and SciPy 1.18.1.
See each plan for exact versions and hashes. Use a matching checkout if
a later version changes a pinned method. The recorded seeds are public.
Reproduction does not give a new blinded assessment.

## How to read the files

| Directory | Independent base draws | Variants | What changed |
| --- | ---: | ---: | --- |
| [development](development) | 120 | 120 | Nominal, single changes and missing gauges |
| [final](final) | 2,400 | 4,900 | New combinations, direction of loading, drift and memory |
| [drift](drift) | 1,400 | 3,500 | Signed drift and previous-load effects, plus static checks |
| [mechanisms](mechanisms) | 400 | 3,200 | Balanced tests for each optical effect |
| [relaxation](relaxation) | 160 | 3,200 | Test whether older loads look like optical drift |

Each completed directory contains a `plan.json` with the seed and method
hashes, `observations.jsonl.gz` with one JSON object per variant,
`results.json` with aggregate measurements and a `manifest.json` of
checksums. To see one complete case, run

```sh
python -c 'import gzip,json; f = gzip.open("benchmarks/spring-v1/final/observations.jsonl.gz"); print(json.dumps(json.loads(next(f)), indent=2))'
```

In all directories except mechanisms, each policy's `steps` indexes the case's
shared `readings` in order. For mechanisms, `records` is already ordered.
Every acquisition stores four simulated raw readings in mm. A model
revision consumes time with no raw readings. The hidden `case` or `hidden`
and `reference` belong to the evaluator. The private simulated tangent
fixture has a distinct noise stream and shares the specimen law. Stiffness
error and interval coverage use the exact latent tangent stiffness.
Policies see released readings and affordable actions. Investigators know
the generator. Paired variants share the apparatus and the noise of the
same action and occurrence, so counting variants as independent would
overstate precision.

## 1. Does adaptive contrast beat a fixed schedule?

[Primary plan](../../docs/arena/PROTOCOL.md) · [Results](final/results.json) · [Paired intervals](paired-supplement.json)

With 100 cases for each of 11 previously withheld combinations, contrast
got **1,087/1,100** exact diagnoses and the all-channel fixed schedule got
**1,084/1,100**. There were 15 contrast wins, 12 losses and 1,073 ties.
The paired difference was +0.27 percentage points (95% stratified bootstrap
interval −0.64 to +1.18, two-sided exact McNemar p = 0.701). There is no
demonstrated advantage here. Information gain got 1,092 right and the
[separate direct estimator](../../examples/arena/independent_policy.py)
got 1,099. The original optical-only target-variance selector and an
endpoint schedule could not separate spring from support. Both abstained
on all 1,100. The missing-gauge cases are a separate, visible impossibility
check.

The stress tests explain the next study. With only a positive time trend,
contrast got 59/300 right and 68 of its 112 confident decisions were wrong.
A change in force direction also reduced accuracy on matched linear springs
from 398/400 to 326/400. The [RATTLE check](mechanics.json) compares a
constrained integration with an angular solution and an equilibrium root.
A curvature alarm alone does not identify the mechanism.

The development plan records the checkout before the then-new runner
was committed. Its content hashes match the frozen sources. The first
study has 41,600 scored runs. The history-only reordering is specified
in the protocol and present in the rows, although the plan's common
selector list omits it. Very small p-values for the optical controls
underflow to zero in the original floating-point output. The supplement
gives their finite values and adds descriptive paired intervals.

## 2. What if the optical readings change during the trial?

[Follow-up plan](../../docs/arena/BRACKET.md) · [Results](drift/results.json) · [Recovery](drift/recovery.json)

After seeing the first failures we designed a policy called **bracket**.
It repeats zero before and after a load and later in the run. Its estimator
fits a time trend and an offset proportional to the previous load. The
follow-up drew new cases. The following rows use 1,800 dynamic variants
of 300 independent setups.

| Procedure | Exact | Wrong / confident | Covered / estimated | Relative RMSE | Mean s |
| --- | ---: | ---: | ---: | ---: | ---: |
| Bracket | 1,711 | 0 / 1,503 | 1,747 / 1,785 | 0.379% | 58.97 |
| Earlier contrast | 740 | 239 / 874 | 1,030 / 1,179 | 1.247% | 59.22 |
| Fixed | 481 | 166 / 537 | 765 / 825 | 0.388% | 59.00 |
| Same fixed purchases reordered | 1,008 | 222 / 893 | 1,435 / 1,665 | 2.896% | 59.00 |
| Information gain | 675 | 176 / 672 | 825 / 1,037 | 1.277% | 58.28 |
| Direct | 565 | 46 / 225 | 924 / 1,065 | 2.112% | 54.26 |
| Static fit on bracket readings | 390 | 90 / 361 | 570 / 644 | 0.729% | 58.97 |

Confidence requires joint support of at least 0.90. RMSE is root mean
square relative stiffness error among estimates. An uncertain cause can
still allow a stiffness interval. Counting missing intervals as misses,
bracket covered 1,747/1,800 eligible cases and contrast covered 1,030/1,800.
The accuracy difference was +53.94 percentage points (95% paired
cluster bootstrap +51.11 to +56.78). On stable variants bracket got
576/600 right against 598/600 for contrast. On fresh draws of the old
combination families it got 1,070/1,100 against 1,088/1,100.

Every dynamic target includes the sensor label. This comparison cannot
show which optical effect was recognized. The last row reuses bracket
readings, giving 21,000 acquisition runs and 3,500 refits across all
blocks. On eight variants of one setup the residual check ended the
procedure after 54 s before an optional observation. All eight are retained.
The plan called the final observation a repeat. The frozen implementation
could also buy a first 0.2 N reading. It did so on 12 of 3,500 follow-up
variants and 11 of 3,200 mechanism variants. The stored action, cost
and fit reflect the actual load.

The [interrupted attempt](bracket) recorded 1,067 variants before a
grouped probability exceeded one by floating-point roundoff. The
[repair](https://github.com/nazeeh111/InstrumentZero/compare/ad1d06875cfd8a8ffce4cf49043d0fefc3aa3c0c...682a8a22298e5c52fa20e02eb2b84ece217ed3d5)
bounds numerical roundoff and adds same-draw recovery. Every completed
row matched byte for byte after replay. This prefix contributes no extra
trials.

## 3. Can the policy tell drift from memory?

[Balanced design](../../docs/arena/SPECIFICITY.md) · [Results](mechanisms/results.json)

Each effect was present 1,600 times and absent 1,600 times. Each call
used a 0.5 marginal probability threshold, even when the public diagnosis
was unresolved. The paired control used only the three zero readings.

| Effect | Detected / present | Rejected / absent | Balanced accuracy (95% cluster interval) | Zero readings only |
| --- | ---: | ---: | ---: | ---: |
| Time drift | 1,273 / 1,600 | 1,591 / 1,600 | 89.50% (87.78–91.22%) | 84.13% |
| Previous load | 1,281 / 1,600 | 1,576 / 1,600 | 89.28% (87.41–91.00%) | 83.13% |

Both answers were correct together on **2,559/3,200** variants (79.97%).
The estimator fits parameters within each trial. Its design and thresholds
were fixed before the draw. The numerical comparisons are specific to a
generator that shares the estimator's time and memory laws.

**Exploratory breakdown.** When both effects were present, only 489/800
decisions identified both. At the bottom quarter of each designed
magnitude range, it detected drift on 131/404 positives (0.05 to below
0.125 mm/min) and memory on 138/404 (0.045 to below 0.1125 mm/N).
The reader prints the four-way table and these counts. They do not
establish detection limits. Unknown relaxation, friction, force errors
and laboratory performance remain open.

## 4. Can older loads masquerade as drift?

[Design](../../docs/arena/RELAXATION.md) · [Paired results and diagram](relaxation) · [Independent raw check](../../scripts/check_relaxation.py)

A 12-second memory of earlier loads raised the original bracket policy's
false drift calls from **11 to 269 out of 320**. Changing both the order
and the history model brought the count down to **13**. It also reduced
detection of genuine drift from 223/320 to 146/320. All four procedures
are compared on the same 160 simulated apparatuses under five laws.
The extra test is outside the first three studies. To check the new
simulation, run these commands from the repository root.

```sh
python scripts/check_relaxation.py
python scripts/relaxation_study.py --verify benchmarks/spring-v1/relaxation --rerun
```

## Recorded evidence and operations

- [Recorded replay](recorded.json) derives from Dera, Konopacka and Jarząbek,
  [Mendeley Data v1](https://doi.org/10.17632/syjkdyzmxj.1), Figure 7,
  [CC BY 4.0](../../data/nickel-sensor/CC-BY-NOTICE.txt). We fit a clock and
  a calibration on prefixes and compared predictions with 100 later force
  values. The 0.2361 N error is sensitive to timing. The cause remains
  unresolved. Software edits appear separately as `injected_data_faults`.
- [Local probes](probes/report.json) ran five client sessions and a separate
  lost-reply drill against a simulated service. The record includes
  elapsed time, processor time and database size. No human participants,
  external service window, lab operation or financial cost was measured.
- [Operator requirements](../../docs/arena/OPERATOR.md) describe the
  equipment, independent checks, resets and human supervision still needed.
