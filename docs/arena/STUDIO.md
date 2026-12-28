# Diagnose a simulated spring

Launch `instrumentzero lab --port 58134` after installing [the package](../../README.md).
Open [Spring diagnosis](http://127.0.0.1:58134/arena). The browser sends a seed,
a policy name and the selected actions to the local Lab. No sensor runs.

## Try the first trial

1. **Read the curve.** Seed 42 opens with three optical measurements. They use
   16 of the 60 simulated seconds. Switch to **From nominal** to see the
   difference from the expected 13.5 mm of travel per newton. A softer spring
   and a more compliant mount can both increase travel.
2. **Check the mount.** Use **Take step** with **Diagnostic contrast**. Select
   the added action in the trial log. **Inspect step** shows who chose the
   action, the calibration version and the four simulated readings behind
   the mean. The drawing shows nominal geometry. The log's ± value is the
   assumed standard deviation of the mean.
3. **Check the optical scale.** Take the next suggested step. The rigid
   standard constrains the optical gain and offset in combination with the
   other readings. On this seed the diagnosis now points to the mount.
4. **Finish the trial.** **Run policy** takes the remaining suggested steps.
   **Pause** lets the current request complete and prevents the next one.
   **Finish & reveal** scores the current diagnosis, even if time remains.
   The score uses the simulator's known parameters. A separate simulated
   readout supplies a noisy cross-check.
5. **Repeat it.** Save the JSON, reset and run the same policy. The same seed,
   opening choices and sequence reproduce the score. A saved file includes
   the request, each action's selection method and the Lab response. Only a
   finished response contains the hidden condition.

## Change the question

Use **Choose another action** to repeat a load, add a gauge, check calibration
or spend time fitting curvature. Some trials lack both independent gauges.
Repeated optical readings then cannot separate spring travel from support
motion. The correct answer can be **Unresolved** with no stiffness estimate.

For a fair comparison from the first action, open **New trial**, keep the same
seed and clear the checkbox for opening readings. Select each policy in turn
and use **Reset** between runs. Preset readings and manual choices use the
same budget as policy requests. A mixed sequence describes your own run.

This public-seed workspace is for development. Its hidden condition is
recoverable from the [simulator](../../src/instrumentzero/arena/simulator.py).
The [policy code](../../src/instrumentzero/arena/policies.py) and
[scoring rule](../../src/instrumentzero/arena/scoring.py) explain the choices and points.

## Try drift or load memory

Select **New trial**, then **Drift and previous load** and seed 42. Clear the
opening-readings checkbox. Choose **Bracket for drift** and run the policy.
The unloaded readings before, immediately after and late in the sequence
make the time and previous-load terms separately estimable. **Mixed
conditions** hides which of those terms, if either, is active. The
[RATTLE option](MECHANICS.md) exercises a different force direction.

## Watch the load effect fade

In **New trial**, choose **Load relaxation**, enter seed 42 and clear the
opening readings. Select **Fit decaying memory** and run the policy. It
tries five explanations for load memory, from the immediately preceding
load to responses that can persist for many steps. The two percentages
under the diagnosis estimate the chances of optical drift and load memory.
The drift is a change in sensor output in mm per simulated minute. The simulator clock is exact.
Neither identifies how long this spring's optical readout takes to recover.

Choose **Finish & reveal**, then **View optical offsets**. Compare the
two unloaded readings in steps 6 and 7. Over those five seconds the
memory offset shrinks from −0.078 to −0.025 mm while the optical drift grows
from +0.033 to +0.038 mm. The signed bars use the same scale. The reading
also includes the sensor's baseline and simulated noise.

Each row shows the time spent on the action and the reading at its start.
The simulator uses the full duration of each load to compute later offsets.
The gauges apply force, but their readings are independent of optical
offsets. The rigid standard reads the optics while unloaded. Revising the
model gives the spring time to recover. The [response law](RELAXATION.md)
explains why even an unloaded reading can retain a trace of earlier forces.

Try seed 3 twice from an empty log, once with **Bracket for drift** and
once with **Fit decaying memory**. The bracket assigns nearly 100% probability
to optical drift. The decay policy assigns about 25%. Reveal either trial to
see why this is a useful test. There is no optical drift, and the load effect
takes about 27 seconds to fall to 37% of its initial size at rest. The two
policies use different measurement orders as well as different models.

## Compare and reopen trials

After revealing a result choose **Compare all policies**. Each of the eight policies starts
with an empty history and the same 60-second limit. Expand any row to read its
action sequence. A manual run or one started with opening readings may differ.

To continue a saved session choose **New trial → Open saved JSON**. The
local Lab recomputes the sequence and checks the saved readings and declared
policy choices. If the file does not match, the current trial survives. A
manual attribution cannot authenticate the person who chose an action.

## Check the browser workflow

With Chrome, the package and Python Playwright installed, run
`python tests/browser_arena.py --screenshots outputs/arena-views` from the checkout
using a fresh output directory. The script opens its own loopback Lab, tests
reset, replay, downloads, recovery from mismatched replies and an ambiguous
trial. It checks the optical offsets against the simulator's sum of earlier
loads and captures views at 1440, 390 and 320 CSS pixels.
