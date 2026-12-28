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

After revealing a result choose **Compare all policies**. Each policy starts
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
reset, replay, downloads, recovery from a mismatched response and an ambiguous
trial, and captures views at 1440, 390 and 320 CSS pixels.
