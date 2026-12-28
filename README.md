# InstrumentZero

**Estimate how fast a vibration dies away.**

The Ringdown studio generates a seeded vibration and estimates its frequency and decay. Inspect the processed samples against the fitted envelope, then export the record, inputs and executable source. The separate Lab supports recorded observations and file-based stiffness sessions.

[Run the simulation](#instrumentzero-edge--v030-simulation-studio) · [Model and units](docs/edge/SIMULATION.md) · [Recorded fork](docs/ACOUSTIC_INSPECTION.md) · [Recorded-data Lab](#from-an-ordinary-question-to-a-measurement) · [Validation and limits](docs/NO_EQUIPMENT_VALIDATION.md)

<picture>
  <source media="(max-width: 600px)" srcset="docs/presentation/studio-trace-mobile.png">
  <img src="docs/presentation/studio-trace.png" alt="Ringdown studio showing the processed acceleration samples and fitted upper and lower envelopes. Seed 9132301 gives a fitted decay of 0.44992 per second." width="840">
</picture>

The custom example below starts at **9.75 Hz** with an exponential decay rate of **0.45 s⁻¹**. The plotted signal starts after filter startup. Its fitted envelope describes attenuation, and the sample control reads individual plotted values in seconds and m/s². The frequency resolution and declared clock envelope carries no validated confidence level. [Recorded float64 reference and original case](examples/edge/simulation-confirmation-v0.3-final/custom-1.json) · [Figure provenance](docs/presentation/README.md).

Current source is unreleased `0.3.1.dev0`; the historical `v0.3.0` release predates the file-only stiffness sessions and reviewed Lab presentation. Those sessions retain inputs and calibration revisions, and reopening recomputes the result. Calibration basis is a user declaration, not an independently verified certificate. Public recorded-data checks, synthetic studies and physical validation remain distinct throughout the Lab.

## Spring diagnosis

Run `instrumentzero arena demo --out demo.json` to compare two client
sessions after a reset. Then use `instrumentzero arena verify demo.json`.
[Write a policy](docs/arena/CLIENT.md) · [Protocol](docs/arena/PROTOCOL.md) · [Service rehearsal](docs/arena/PILOT.md)

[Open the simulated spring workspace](docs/arena/STUDIO.md) after starting the Lab at `http://127.0.0.1:8765/arena`.

A softer spring and a moving mount can produce the same optical curve. Give a
policy 60 simulated seconds to choose between a repeat, another load, a scale
check, an independent gauge and a model revision. Run `instrumentzero arena run`
after installation. The [diagnostic guide](docs/arena/DIAGNOSIS.md) explains
when the answer must stay unresolved. Compare a [constrained mechanical
simulation](docs/arena/MECHANICS.md) with a separate [recorded sensor
check](docs/arena/RECORDED.md). No live rig or operator trial is claimed.

## InstrumentZero Edge · v0.3.0 simulation studio

A complete local simulation workflow: create a seeded signal, estimate resonance and damping when identifiable, compare three processing placements, and export every sample with executable source. No hardware or paid API is required.

```sh
git clone https://github.com/nazeeh111/InstrumentZero.git
cd InstrumentZero
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-runtime.lock
python -m pip install --no-deps .
instrumentzero edge simulate --scenario custom_ringdown --frequency 9.75 \
  --decay .45 --noise .0006 --amplitude 1 --seed 9132301 --export custom.zip
instrumentzero edge simulate --scenario silence --export rejected.zip
instrumentzero lab --port 58134
# Open http://127.0.0.1:58134/edge
```

A free C99 compiler is required. CLI exports preserve any existing file at the destination and require a filesystem that supports hard links.
In the custom example, frequency is in Hz and
the exponential decay parameter is per second. These are inputs to an idealized
signal generator, not measurements from a physical instrument. The interface
exposes frequency, decay, noise, amplitude and seed, plus reduction, raw validation and resource budgets. It separates error against the analytic model from C-versus-float64 processing agreement. Rejected signals remain inspectable; every edit invalidates stale results and exports.

Raw-host, calibrated-edge and filtered-edge paths run the same C core through actual packet encoding/decoding in software. The planner uses measured host costs and declared models. It can tie fixed edge or prefer the host. These are simulation and numerical results, not physical measurements or MCU performance claims. The analytic generator is not a material or finite-element beam solver.

![Installed simulation studio, custom signal and truth check](assets/edge-simulation/workspace.png)

[Current walkthrough](assets/edge-simulation/instrumentzero-simulation-walkthrough.mp4) · [Editable timeline and captures](assets/edge-simulation/) · [Quickstart](docs/edge/README.md) · [Model equations and scope](docs/edge/SIMULATION.md) · [Executed acceptance evidence](docs/edge/SIMULATION_VALIDATION.md) · [API](docs/edge/API.md)

The original recording Lab and provisional hardware source remain as optional extensions and history. Physical validation is outside the simulation project's completion scope.

## From an ordinary question to a measurement

**“How stiff is this spring?”** Supply known forces and calibrated video positions or an SI displacement CSV. Fit the unknown offset and compliance, propagate shared length/force calibration uncertainty, and convert a positive compliance interval into stiffness. Then compare feasible loads by expected variance reduction per second. A recommendation remains a proposal until someone actually makes the measurement.

The **recorded stiffness replay** starts from three source observations, selects an existing actuator setting before revealing its measured force, updates stiffness, then checks four held-out reference-force readings. On this small source experiment, error falls from **0.07186 to 0.04005 N RMSE**. A conventional endpoint choice ties the selector; another observation slightly worsens reference error. These are reused real records, not newly executed physical actions. [Run and reproduce the replay](docs/REPLAY_VALIDATION.md).

![Actual recorded replay and held-out reference check](assets/validation-v0.2/held-out-reference.jpg)

[Watch the recording-based validation walkthrough](https://github.com/nazeeh111/InstrumentZero/releases/download/v0.2.0/instrumentzero-validation-demo.mp4) · [Editable source](assets/validation-v0.2/)

The separate controlled example estimates **80.68 N/m** for a simulated 80 N/m spring and proposes **2 N** as the next load. It is labeled synthetic. Fine-noise inference can reject the authentic nickel curve rather than certify an inconsistent model.

![Current Lab showing the synthetic spring model, residuals and proposed next measurement](assets/current-lab/synthetic-0.3.1-dev.png)

[Capture details](assets/current-lab/README.md) · [Historical v0.1 Lab image](assets/lab-model-v0.1.jpg)

[Watch the original Lab walkthrough](https://github.com/nazeeh111/InstrumentZero/releases/download/v0.1.0/instrumentzero-demo.mp4) · [Editable source](assets/launch-v0.1/)

**“What is this sound’s resonance?”** Import audio or deliberately record a microphone. The authentic CC0 tuning-fork example estimates approximately **440.21 Hz**. Its creator-stated 440 Hz label is a nominal comparison, not a traceable frequency certificate. Its envelope includes resolution, window variability and declared clock uncertainty; arbitrary-audio 95% coverage is not established.

<picture>
  <source media="(max-width: 600px)" srcset="docs/presentation/fork-mobile.png">
  <img src="docs/presentation/fork.png" alt="The 27.29 s recording shown as amplitude ranges. The shaded first 10 s give 440.208 Hz. Four successive fits increase from 440.184 to 440.231 Hz. The clock is unverified.">
</picture>

**Inspect the same recording.** From the checkout, run
`instrumentzero demo acoustic --export fork.zip`. In the Lab, choose
**Acoustic resonance** and load the example. Use the arrow keys under
**Inspect the recording** to check each amplitude range. The shaded
interval identifies the samples used for the frequency fit. The source
is checked against its PCM digest and declared rate before the example
opens. [Read the four fits and reproduce the result](docs/ACOUSTIC_INSPECTION.md).

The new **PTB calibrated acoustic comparison** uses 1,089 matched recorded sound-level observations from HiFUSPEx and a separate reference instrument. It reproduces the published **0.71 dB mean difference / 5.95 dB twice spatial SD**. Both source microphones include pressure-sensitivity calibration metadata. That does not establish a sample-clock certificate or independently reconstructed raw-WAV-to-Pa conversion.

![Actual source-calibrated acoustic reference comparison](examples/ptb-validation-v0.2/calibrated-reference.png)

## Run the Lab

Python 3.11 or newer; Python 3.13 was used for release evidence.

```sh
git clone https://github.com/nazeeh111/InstrumentZero.git
cd InstrumentZero
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
instrumentzero lab
```

Open **http://127.0.0.1:8765**. For an occupied port, use `instrumentzero lab --port 8781`. Windows activation: `.venv\Scripts\activate`.

No sensor starts automatically. Load labeled examples, import measurements, or choose a camera/microphone after arranging a suitable experiment. Selected numeric signals go to the loopback Python engine. There is no telemetry or cloud model call. The camera tracker retains captured pixel positions, not video footage. Keep original recordings and calibration records.

## The compiler

```mermaid
flowchart LR
  Q[Question + equipment + constraints] --> D[Model + identifiability]
  D --> C[Calibration + procedure]
  C --> E[Human acquisition / recorded import]
  E --> I[Inference + residuals + uncertainty]
  I --> N[Next informative measurement]
  N --> E
  I --> V[Reference check + evidence package]
```

- **Measure honestly:** explicit N, m, Hz and seconds; unknown offsets; positive-parameter checks; distinct-load and sampling requirements.
- **Keep calibration shared:** another thousand frames cannot average away the same incorrect pixel scale or clock.
- **Challenge the model:** inspect curvature, residual inconsistency, competing peaks, clipping, silence, boundary leakage and nonstationarity.
- **Take the evidence with you:** ZIPs include exact observations, calibration, source digests, procedure, assumptions, result, environment and executable engine source.
- **Choose deliberately:** exact target-variance/cost design is the default. A compact learned acquisition model is trained and evaluated rather than promoted without evidence.

## CLI and Python

```sh
instrumentzero demo stiffness
instrumentzero demo stiffness --recorded
instrumentzero demo acoustic
instrumentzero replay --budget 4 --policy information_gain --export replay.zip
instrumentzero validate-calibrated --export ptb-evidence.zip
instrumentzero compile examples/stiffness-spec.json
instrumentzero analyze examples/stiffness-spec.json examples/stiffness.csv --export spring.zip
instrumentzero analyze examples/acoustic-spec.json data/tuning-fork-440Hz.wav --export resonance.zip
```

CLI exports require a new destination. Existing files, including observation inputs and earlier evidence, are never replaced. Exports are staged and flushed before publication; after a failed write, retry the same unoccupied destination.

```python
import csv, json
from instrumentzero import MeasurementSpec, compile_experiment, analyze_stiffness
spec = MeasurementSpec.parse(json.load(open("examples/stiffness-spec.json")))
plan = compile_experiment(spec)
with open("examples/stiffness.csv", newline="") as stream:
    result = analyze_stiffness(spec, list(csv.DictReader(stream)))
print(result["quantity"], result["next_experiment"])
```

[Tutorial](docs/TUTORIAL.md) · [API and units](docs/API.md) · [Coding-agent integration](docs/AGENT_INTEGRATION.md) · [Adapter boundaries](docs/ADAPTERS.md)

## Does adaptive design help?

The [technical report](docs/RESEARCH.md) includes **5,400 paired synthetic trials**, nine policies, four regimes, equal acquisition budgets, a learned surrogate, calibration/cost ablations and confidence intervals. Data and weights are retained in [benchmarks/release-0.1.0](benchmarks/release-0.1.0).

| Nominal simulated protocol | Stiffness relative RMSE |
|---|---:|
| Uniform video | 3.09% |
| Fixed gauge endpoints | 0.94% |
| Exact target variance / cost | 0.89% |
| Learned acquisition surrogate | 0.88% |

Adaptive design beats uniform video largely by choosing a more precise, better-calibrated modality. Its nominal advantage over fixed gauge endpoints is statistically uncertain. The learned model is slower and adds no demonstrated practical benefit, so it does not replace the cheap exact calculation.

Ignoring calibration cuts nominal interval coverage to **60.7%**. Unmodeled drift cuts exact-design coverage to **34%**. A wrong linear model produces roughly **24% error and zero coverage** in the nonlinear stress test. These failures are part of the release.

![Benchmark error under nominal and violated assumptions, all simulated](benchmarks/release-0.1.0/error_by_regime.png)

## Reopenable stiffness sessions

For file-based stiffness observations, keep an immutable history of batches and shared calibration revisions:

```sh
instrumentzero session start spec.json --out session-0.json
instrumentzero session append session-0.json initial.csv --label 'Initial observations' --out session-1.json
instrumentzero session append session-1.json followup.json --label 'Follow-up' --out session-2.json
instrumentzero session calibrate session-2.json calibration.json --basis "Describe this revision’s calibration basis" --out session-3.json
instrumentzero session review session-3.json --export session-export.json
instrumentzero session review session-export.json
```

Every output must be a fresh path. JSON or CSV observation batches and JSON calibration files are embedded as exact source bytes with labels and hashes. Review recomputes each historical observation prefix with the calibration in force at that revision; earlier inputs and estimates are not rewritten. Each calibration revision uses its own `--basis`; if omitted, its basis explicitly says no revision-specific certificate is verified. The comparison reports changes and existing model diagnostics, not a causal or physical-accuracy claim. Refused analyses remain visible. Export contains the complete session and a review; reopening recomputes instead of trusting saved results. Checksums detect changes but do not authenticate input, calibration values are user-declared, and no sensor or physical action is started. This session workflow currently supports stiffness; the existing separate acoustic commands remain available.

## Reproduce and contribute

The [data inventory](docs/DATA.md) separates unchanged source files, conversions and assumptions. Authentic sources include a CC0 microphone recording, NIST load-cell observations, and Dera et al.’s CC BY force-sensor observations. None was collected live by InstrumentZero. Published coefficient agreement is a numerical check; held-out reference observations have narrower independence than a new calibrated laboratory experiment.

```sh
python -m pip install -e '.[dev]'
python -m pytest -q
python data/reproduce.py
python data/calibrated-v2/verify.py
node --test tests/browser-acquisition.mjs
python scripts/validate_acquisition.py --output examples/my-acquisition-check
python scripts/validate_acoustic.py --trials 100 --output examples/my-acoustic-check
python scripts/validate_calibrated.py --output examples/my-ptb-check
python scripts/validate_real.py --output examples/my-validation
python scripts/benchmark.py --trials 150 --training-states 1500 --output benchmarks/my-run
```

Use fresh evaluation output directories. See [contribution opportunities](CONTRIBUTING.md), [release notes](CHANGELOG.md), [research foundations](docs/FOUNDATIONS.md), and [security boundaries](SECURITY.md).

Code is **MIT**. Data and the retained paper have separate terms in [the data documentation](docs/DATA.md). InstrumentZero builds on NumPy/SciPy and established experimental-design research. It does not claim to invent Bayesian design, learned sequential policies or general autonomous science.

