# Run a policy on your computer

The benchmark service runs locally. You can run both sides on one computer,
or keep the service on a trusted operator machine and let an invited
participant connect over an approved HTTPS deployment. No hosted service,
public queue, physical rig or pilot is available here.

## Try two fresh sessions

Install the package as in the [quickstart](../../README.md). These commands
run the policy on the client and start a separate service process for each
session. No port, browser, account or equipment is needed.

~~~sh
instrumentzero arena demo --policy contrast --seed 42 --out demo.json
instrumentzero arena verify demo.json
~~~

Expect a mount change, a charge of 60 simulated seconds and a matching
score after reset. Inspect both trials in the file. The service measured a
new simulated zero, 10 mm span and unloaded return before each intervention.
The verifier checks the measurement sequence, calibration, event order,
cost and score. It checks the zero and span differences between consecutive
resets against the broker's 0.10 mm limit. These checks establish consistency.
Anyone with the code can create a new example.

The eight client policies include the [drift-aware bracket](BRACKET.md) and
[six original selectors](DIAGNOSIS.md) plus an experimental
[decay model](RELAXATION.md). Use `--kind mixed` for a hidden mix of
time dependence, previous-load effects, static changes and controls. The
paired simulator comparison is available in the Lab and the CLI.

~~~sh
instrumentzero arena demo --kind mixed --policy bracket --seed 117 --out mixed.json
instrumentzero arena compare --kind mixed --seed 117 --out comparison.json
instrumentzero arena verify comparison.json
~~~

The verifier also accepts JSON from **Save JSON** in the Lab, `arena run`
and `arena replay`. For an archived comparison, pass `--data-dir data`
from the repository root. For an outside service submission, verify a
closed operator audit. A participant status response alone is insufficient.

## Compare a participant with all built-in procedures

After a block of final simulations closes, use the [paired grading guide](GRADING.md)
to reproduce the participant scores and compare the eight built-ins on
the same hidden apparatuses. Keep the original roster, including failures.

## Compare different assumptions about the sensor

Run the same development case with and without the ability to remember
older loads. The original bracket estimates a trend in time and an effect
of one earlier load. The decay policy averages over five possible history
laws. At the end of each run compare `estimate.drift_probability` with
`result.history.drift_mm_per_min`. A high probability can be wrong.

~~~sh
instrumentzero arena demo --kind relaxation --policy decay --seed 3 --out decay.json
instrumentzero arena verify decay.json
instrumentzero arena compare --kind relaxation --seed 3 --out histories.json
instrumentzero arena verify histories.json
~~~

This case was chosen to illustrate a failure. It has no population weight.
The simulation does not supply a safe exposure time or a dynamic calibration
for a physical sensor. The current comparison export includes eight methods.
The verifier can still read the original seven-policy comparisons.

## Replay a disclosed evaluation case

The supplied [final-case script](../../examples/arena/blind_trial.py) runs
the bracket procedure over the local service. The client sees no answer
during the trial. After submission the operator side releases an audit.
The script recomputes the full action path and stiffness estimate and
checks the numerical derivative of the independent simulated fixture.
The point score uses the simulator's exact small-angle stiffness.
The script prints the largest absolute difference between stored and
regenerated raw measurements. Math libraries can round the same Gaussian
draw slightly differently. A simulation receipt permits differences of
at most 10⁻¹² mm on regenerated samples and means and 10⁻¹⁰ N/m on
the derived fixture stiffness. The two stored copies of each released
reading must agree exactly. The jobs, settings, calibration, charges
and score are still checked exactly.

~~~sh
python examples/arena/blind_trial.py --replay examples/arena/closed-trial.json
python examples/arena/blind_trial.py --out new-trial.json
python examples/arena/blind_trial.py --replay new-trial.json
~~~

The stored example is now public. A new run can have a different outcome,
including a correct refusal to estimate stiffness. This demonstration
isolates the policy inputs on a trusted machine. For an independent
evaluation, keep the ticket and database on different machines, withhold
the audit until the planned release and use the service procedure below.
There is also a [Rust participant](../../examples/arena/rust/) that uses
the same client and supplies its own diagnosis.

## Work through a trial

Keep the private database and the participant capability in separate locations
on a real deployment. This single-machine demonstration uses a new directory
under the ignored workspace. Change the ticket filename for every session.
The commands assume a POSIX shell.

~~~sh
umask 077
mkdir -p .arena
instrumentzero arena start --store .arena/rig.sqlite --seed 42 --ticket .arena/one.ticket.json
instrumentzero arena send --local .arena/rig.sqlite --ticket .arena/one.ticket.json '{"op":"status"}'
instrumentzero arena send --local .arena/rig.sqlite --ticket .arena/one.ticket.json '{"op":"request","key":"first","action":"zero"}'
instrumentzero arena play --local .arena/rig.sqlite --ticket .arena/one.ticket.json --policy contrast
~~~

The client continues from the saved readings. Repeating a completed play
returns the frozen submission. The local transport runs the same bounded
JSON requests over pipes. Its caller already has the database, so it is
unsuitable for enforcing participant blinding against that caller.

For network testing run the service on the operator's machine. Keep its
terminal open. Start a new session using the same store after the previous
session closes.

~~~sh
instrumentzero arena start --store .arena/rig.sqlite --phase final --ticket .arena/two.ticket.json
instrumentzero arena serve --store .arena/rig.sqlite --port 8766
~~~

In a second terminal on that host, run

~~~sh
instrumentzero arena play --url http://127.0.0.1:8766 --ticket .arena/two.ticket.json --policy information
~~~

Development returns the score after submission. A final session draws its
own seed. A participant cannot set the seed, reset the slot or retrieve
the private conditions. No final result is returned through participant
commands. The operator can release a simulation receipt after closing the
evaluation window, using the session identifier from start.

~~~sh
instrumentzero arena audit --store .arena/rig.sqlite --session=SESSION_ID --out final.json
instrumentzero arena verify final.json
~~~

The supervisor is trusted and can see the database. The software does
not establish that a person respected the embargo or used a separate
device. Review every export before sharing. A supervised input export
includes private evidence and has no simulation verification path.

## Implement a selector or replace the entire diagnosis

A policy is a local callable. It sees the observed prefix and a list of
affordable action IDs. It returns either one of those strings or the final
answer. Here is a complete selector using the shared inference engine.

~~~python
import json
from pathlib import Path
from instrumentzero.arena.client import Client
from instrumentzero.arena.inference import infer
from instrumentzero.arena.scoring import prediction

def decide(records, choices):
    seen = {r["action"] for r in records}
    for a in ["zero", "high", "mid", "calibrate", "mount", "reference", "revise"]:
        if a in choices and a not in seen:
            return a
    return prediction(infer(records).estimate())

ticket = json.loads(Path(".arena/two.ticket.json").read_text(encoding="utf-8"))
client = Client(ticket, url="http://127.0.0.1:8766")
print(client.play(decide))
~~~

Use a fresh ticket for this example. An existing finished session stays
closed. To run locally instead, use a context manager.

~~~python
from instrumentzero.arena.transport import local

with local(Path(".arena/rig.sqlite")) as request:
    print(Client(ticket, transport=request).play(decide))
~~~

For an estimator independent of the mixture model, see the
[standalone participant example](../../examples/arena/independent_policy.py).
Its zero and midpoint repeats bracket the main measurements and check
drift. Its intervals ignore model selection. Use a new development ticket.

~~~sh
instrumentzero arena start --store .arena/rig.sqlite --ticket .arena/three.ticket.json --seed 45
python examples/arena/independent_policy.py --local .arena/rig.sqlite --ticket .arena/three.ticket.json
~~~

## Protocol for other languages

Use one JSON object per POST to `/v1/trial` with content type
`application/json`, no browser Origin, one content length, and at most
4,096 UTF-8 bytes. A ticket file is a JSON object with session and token
strings. The body has two fields, the complete ticket under `ticket` and
the desired operation under `command`. Standard input accepts the same
envelope as one line. Replies are JSON objects with a matching session
or an error message. The policy never uploads code.

| Operation | Required fields besides op | Result |
|---|---|---|
| status | none | Current readings, menu, charges and pending job |
| request | key, action | Submit once. Simulation resolves immediately in ordinary use. |
| lookup | key | Saved job state, including after a lost reply |
| cancel | key | Cancel before claim or quarantine after claim |
| finish | submission | Freeze one prediction. Identical retries return the saved result. |

Keys are 1–64 ASCII letters, digits, hyphens or underscores. Leave the
`step-` prefix for automated play. Use the original key for the same
operation. Do not make a new request after a timeout until you reconcile
the old one. At most one outstanding job and 64 distinct keys are allowed.
Use [the recovery guide](QUEUE.md) when a session stalls.

The submission has exactly four keys. Use canonical labels in order, joined
with plus signs for combinations, for example `specimen+sensor+mount+model`.
Other valid diagnoses are `nominal` and `unresolved`.

~~~json
{"diagnosis":"unresolved","confidence":0,"stiffness_n_m":null,"interval_n_m":null}
~~~

A diagnosis requires a positive stiffness and two enclosing bounds in N/m,
each between 0.000001 and 1000000 inclusive. Confidence is between zero and
one. Abstentions use confidence zero and may omit both numerical estimates
by setting both to null. A stiffness requires five independent directions.
A model-change diagnosis needs a paid revision. See the
[measurement table and scoring details](DIAGNOSIS.md).

## Operating boundary

The policy service binds to IPv4 loopback. It has no unauthenticated session
creation, public discovery, file uploads, device driver or public deployment.
For remote testing the operator supplies hosting, a TLS gateway with private
access, rate and request limits, a protected ticket channel, health monitoring,
and event retention. Forward only the policy endpoint and set the upstream
Host header to the actual loopback address with its port. Prevent body
logging. Keep the separate recording Lab private. A leaked ticket gives
control of that session. Abort the slot under the [operator protocol](OPERATOR.md)
after reconciling outstanding work. The database must remain on trusted local
storage under a single operator, with a reliable clock and backups.
