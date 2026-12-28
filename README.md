# InstrumentZero

**What should you measure next when a spring moves farther than expected?**

InstrumentZero is a local lab for choosing measurements. Give a policy **60 simulated seconds** to find out whether the spring changed, the support moved, the sensor drifted or the model missed something. Take each measurement yourself, compare eight strategies, or write a policy in [Python](examples/arena/independent_policy.py) or [Rust](examples/arena/rust).

[Try a trial without installing](docs/arena/WALKTHROUGH.md) · [Run the Lab](#run-the-lab) · [Write a policy](docs/arena/CLIENT.md) · [Read the papers](paper/README.md) · [Check the data](benchmarks/spring-v1) · [Lab and Edge guides](docs/WORKFLOWS.md)

<picture>
  <source media="(max-width: 600px)" srcset="docs/arena/assets/twins-mobile.png">
  <img src="docs/arena/assets/twins.png" width="960" alt="Two simulated springs trace the same optical curve. At 0.8 N one spring moves 11.2 mm and its support moves 0.8 mm. In the other setup the spring moves 10 mm and the support moves 2 mm. Both totals are 12 mm.">
</picture>

## Spring diagnosis

Both setups above give **12 mm at 0.8 N**. Every other optical load agrees too. To tell the setups apart, measure the support or the spring relative to its pivot. If both gauges are unavailable, the right answer is **unresolved**. [See the proof and measurement costs](docs/arena/DIAGNOSIS.md).

The spring benchmark runs in simulation. A separate replay checks a public force recording against a second instrument. There is no live rig, hosted queue or human pilot. These features are on `main` in `0.3.1.dev0`, after the [v0.3.0 release](https://github.com/nazeeh111/InstrumentZero/releases/tag/v0.3.0).

## Run the Lab

Use Python 3.11 or newer. The spring demo needs no sensor, account or API key.

```sh
git clone https://github.com/nazeeh111/InstrumentZero.git
cd InstrumentZero
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
instrumentzero lab
```

Open [Spring diagnosis](http://127.0.0.1:8765/arena). On Windows, activate the environment with `.venv\Scripts\activate`. For a different port, use `instrumentzero lab --port 8781` and visit `/arena` on that port.

1. On seed **42**, three optical readings have used 16 seconds. The full-load reading is 12.229 mm.
2. Choose **Take step**. The mount gauge reads 2.186 mm. Inspect the four samples behind that number.
3. Choose **Run policy** and **Finish & reveal**. Compare the estimate with the hidden condition, then try **Compare all policies**.

[Walk through the controls](docs/arena/STUDIO.md) or run the same public case from a terminal. Use a fresh filename for each export.

```sh
instrumentzero arena demo --policy contrast --seed 42 --out demo.json
instrumentzero arena verify demo.json
```

Expect **mount**, a stiffness estimate near **79.89 N/m**, and **99.425161/100** after each of two resets. [Inspect the single-run measurements](examples/arena/mount-42.json). Points reflect diagnosis, stiffness error and interval quality.

## Test a policy

A policy sees the released measurements and the actions it can still afford. It can repeat a reading, change the force, check a standard, request a gauge or pay to fit a curved response. Its code stays on the participant's computer.

```sh
instrumentzero arena compare --kind mixed --seed 117 --out comparison.json
instrumentzero arena verify comparison.json
```

| Goal | Where to start |
| --- | --- |
| Choose the next action | [Client tutorial](docs/arena/CLIENT.md) and [complete independent estimator](examples/arena/independent_policy.py) |
| Compare your own policy on the same hidden cases | [Paired grading](docs/arena/GRADING.md) and [example results](examples/arena/grade.json) |
| Use another language | [Rust participant](examples/arena/rust) with a six-measurement policy and a Python transport |
| Separate drift from the previous load | [Three unloaded checks](docs/arena/BRACKET.md) and [balanced test](docs/arena/SPECIFICITY.md) |
| Check whether past loads can mimic drift | [Response over time](docs/arena/RELAXATION.md) and the [measurement order search](scripts/design_order.py) |
| Change the direction of force | [RATTLE mechanics](docs/arena/MECHANICS.md) and [numerical checks](benchmarks/spring-v1/mechanics.json) |
| Run a blinded final session | [Operator guide](docs/arena/OPERATOR.md), [queue and recovery](docs/arena/QUEUE.md) and [local probes](benchmarks/spring-v1/probes/report.json) |

Development seeds are public. A final session draws its own hidden condition and keeps the result with the operator. The SQLite queue records requests, observations, calibration versions, charges and disputed outcomes. A lost reply can be looked up before any retry. [What the local service rehearsal tested](docs/arena/PILOT.md).

### Replay a blinded trial

The [released example](examples/arena/closed-trial.json) combined a sensor change, a moving mount and a failure of the linear model. The policy identified all three in **58 simulated seconds**. It estimated **79.94 N/m**. A separate simulated gauge gave **80.11 N/m**. The scoring target was **80.31 N/m**.

```sh
python examples/arena/blind_trial.py --replay examples/arena/closed-trial.json
instrumentzero arena grade --roster examples/arena/roster.json examples/arena/closed-trial.json --check examples/arena/grade.json
python examples/arena/blind_trial.py --out new-trial.json
```

These commands reconstruct the decisions and gauge reading, verify the comparison with eight built-in procedures, then run a fresh hidden case. A new case releases its answer after submission. The policy is blinded. The machine running this example also controls the simulator.

### See a misleading drift alarm

An older load can affect the instrument after unloading. Try **Load relaxation**, seed **3**, with the opening measurements turned off. Run **Bracket for drift**, then reset and run **Fit decaying memory**. Both name the same public causes. Look at their different estimates of time drift, then use **Finish & reveal** and **View optical offsets**. [Step-by-step guide](docs/arena/STUDIO.md)

```sh
instrumentzero arena run --kind relaxation --seed 3 --policy bracket
instrumentzero arena run --kind relaxation --seed 3 --policy decay
```

## Does adaptive design help?

The answer depends on what changes. These are **exact diagnoses in simulation**. Every procedure had the same 60-second cap.

| Test | Result | Interpretation |
| --- | --- | --- |
| 1,100 held-out combinations | Contrast **1,087** · fixed **1,084** | No clear advantage. The paired interval includes zero. |
| 1,800 cases with drift or load memory | Bracket **1,711** · contrast **740** | Repeating zero and fitting time and load history helped under the tested law. |
| 600 stable controls | Bracket **576** · contrast **598** | Modeling extra effects cost accuracy here. |
| 800 cases with both effects present | Bracket identified both in **489** | A general sensor alarm can miss which effects are active. |

The [results and raw readings](benchmarks/spring-v1) include other baselines, wrong confident decisions, interval coverage, cost and one interrupted run. See the [experimental design](paper/spring-diagnosis.pdf) and [rebuild instructions](paper/README.md).

```sh
python scripts/check_spring.py
python scripts/check_relaxation.py
```

Both checks use only the Python standard library. They read the retained measurements without running the policies. [Full policy replay](benchmarks/spring-v1#check-the-numbers) regenerates the decisions.

### When the sensor remembers earlier loads

In a [separate study](benchmarks/spring-v1/relaxation), the apparatus retained part of each load for several measurements. At the tested 12-second time constant, changing both the order and the fit reduced false drift calls from **269 to 13** among 320 cases without drift. It also detected fewer of the 320 genuine trends, **146 versus 223**. See the [controls and limitations](docs/arena/RELAXATION.md).

<picture>
  <source media="(max-width: 600px)" srcset="docs/arena/assets/memory-mobile.png">
  <img src="docs/arena/assets/memory.png" width="960" alt="Original, order-only, fit-only and combined policies made 269, 110, 46 and 13 false drift calls. They detected 223, 204, 83 and 146 actual trends. Each count is out of 320 simulated cases.">
</picture>

## Research papers

| Manuscript | Files |
| --- | --- |
| Separating spring compliance from support motion and optical drift under a measurement budget | [PDF](paper/spring-diagnosis.pdf) · [LaTeX](paper/main.tex) · [arXiv source](paper/spring-diagnosis-arxiv.tar.gz) |
| When load memory mimics sensor drift in a short spring experiment | [PDF](paper/load-memory/load-memory.pdf) · [LaTeX](paper/load-memory/main.tex) · [arXiv source](paper/load-memory/load-memory-arxiv.tar.gz) |

## From an ordinary question to a measurement

**Do two instruments agree?** A [recorded force comparison](docs/arena/RECORDED.md) holds back 100 consecutive force readings. The prediction error is **0.236 N RMSE** under the fitted clock. Shifting assumed sensor times by one second can change the alarm. The cause stays unresolved.

```sh
instrumentzero arena replay --data-dir data --out recorded.json
instrumentzero arena verify recorded.json
```

The recording comes from [Dera, Konopacka and Jarząbek](https://doi.org/10.17632/syjkdyzmxj.1). The [original data and license](data/nickel-sensor) are included. Software-injected faults are separate from the recorded observations.

## InstrumentZero Edge · v0.3.0 simulation studio

[Explore a decaying vibration](docs/WORKFLOWS.md#instrumentzero-edge--v030-simulation-studio), compare three signal-processing placements and export executable C99 source. The [simulation walkthrough](assets/edge-simulation/instrumentzero-simulation-walkthrough.mp4) shows the workflow. Edge simulation requires a C99 compiler.

<a name="the-compiler"></a>
<a name="cli-and-python"></a>
<a name="reopenable-stiffness-sessions"></a>

[Measurement compiler](docs/WORKFLOWS.md#the-compiler) · [CLI and Python](docs/WORKFLOWS.md#cli-and-python) · [Reopenable stiffness sessions](docs/WORKFLOWS.md#reopenable-stiffness-sessions)

## Reproduce and contribute

- [Measurement Lab](docs/WORKFLOWS.md) covers stiffness, the recorded tuning fork, calibration revisions and the earlier 5,400-trial design study.
- [Contributing](CONTRIBUTING.md) covers tests, how to add a policy and how to report a failure. [Scientific checks](https://github.com/nazeeh111/InstrumentZero/actions/workflows/ci.yml) run on Python 3.11 and 3.13.
- [MIT code license](LICENSE) · [Data terms](docs/DATA.md) · [Citation](CITATION.cff) · [Security](SECURITY.md) · [Changelog](CHANGELOG.md)
