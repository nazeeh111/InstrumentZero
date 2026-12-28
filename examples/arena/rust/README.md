# A spring policy in Rust

Rust chooses the next measurement and makes the diagnosis. Python's
[`Client.play`](../../../src/instrumentzero/arena/client.py) handles the
ticket, trial state and transport. Only trial commands go to the service.

## Run two simulated trials

Use a POSIX shell at the repository root, with InstrumentZero installed
and stable `rustc` on your path. The policy uses only the standard library.

```sh
umask 077
mkdir -p .arena
run=$(mktemp -d .arena/rust.XXXXXX)
rustc --edition=2021 examples/arena/rust/policy.rs -o "$run/policy"
for seed in 42 0; do
  instrumentzero arena start --store "$run/rig.sqlite" --seed "$seed" --ticket "$run/$seed.ticket.json"
  python examples/arena/rust/play.py --binary "$run/policy" --ticket "$run/$seed.ticket.json" --local "$run/rig.sqlite"
done
```

In the first trial, look for `mount` after 44 simulated seconds. In the
second, both independent gauges are unavailable. A spring change and base
motion can produce the same optical readings. The policy immediately
returns `unresolved` and withholds stiffness.

For a [separately served trial](../../../docs/arena/CLIENT.md), use the
issued ticket and replace `--local "$run/rig.sqlite"` with
`--url http://127.0.0.1:8766` or the operator's HTTPS origin. Run the same
participant command again to resume from saved observations. Local mode
gives the caller access to the database. Use only a binary you trust.
The bridge runs it as your user without a sandbox.

## Reading the decision

The [static model](../../../docs/arena/DIAGNOSIS.md) assumes a constant
optical zero and gain. A 10 mm standard sets the scale. At 0.8 N the
spring and mount gauges should sum to the corrected optical reading.
Twice the corrected 0.4 N reading should give the same total. Either
discrepancy above 0.25 mm stops the diagnosis.

The policy compares spring and base travel to 10 and 0.8 mm respectively.
It also checks optical zero and span. It declines intermediate deviations
and multiple apparent changes. For a linear spring, stiffness in N/m is
800 divided by spring travel in mm. The interval inverts travel plus or
minus three gauge standard deviations (0.105 mm). The thresholds and
confidence of 0.7 are heuristics. The interval ignores model uncertainty.
Small curvature, drift or load history can pass both checks.

## Local protocol and checks

Each invocation reads one ASCII line of at most 512 bytes. A token such
as `zero=0.01` gives one observed mean in mm. A bare ID such as `mid`
denotes an offered action. Only the six grid settings are supported,
with one observation each. The reply is one line of at most 256 bytes
containing an offered ID, `unresolved`, or five space-separated values
in the order diagnosis, confidence, stiffness, lower bound and upper bound.

```sh
rustc --edition=2021 --test examples/arena/rust/policy.rs -o "$run/check"
"$run/check"
python -m pytest -q tests/test_arena_rust.py
```

With the project's development dependencies installed, pytest checks the
bridge, compiles the Rust tests and policy, and verifies trial receipts
for seeds 42, 0 and 42 after fresh resets. The native test skips only
when `rustc` is absent.
