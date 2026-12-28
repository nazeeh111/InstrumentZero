# Rehearse the service on one computer

Run the real policy client against a separate local service process with
simulated measurements. This exercise counts **zero independent users and
zero physical measurements**. It opens no network listener.

From a checkout with the package installed, choose a new directory.

```sh
python scripts/arena_pilot.py --output outputs/spring-pilot
python -m pytest -q tests/test_arena_pilot.py
```

The [script](../../scripts/arena_pilot.py) writes `plan.json` before launching
the first service. The plan includes the Python version, platform family,
processor architecture and SHA-256 fingerprints of the harness and selected
installed modules. It writes `report.json` on completion and exits with a
nonzero status if any check failed. A plan without a report means the run
was interrupted or failed. Preserve both files when available. Use a new
directory for every rerun.

## What counts as a successful probe?

Each slot starts with an empty budget ledger, a distinct ticket and a
fresh simulated reset on the same SQLite store. The client launches the
installed service over standard input and output, then requests a status,
runs the policy and submits its answer. The local verifier reconstructs
the sensor draws and score from the receipt and checks release of the
slot. A wrong diagnosis can still pass this operational check. The
`correct` field records diagnostic performance separately.

| Slot | Development seed | Policy | Check |
|---:|---:|---|---|
| 1 | 42 | contrast | Baseline |
| 2 | 42 | fixed | Same specimen, changed selector |
| 3 | 0 | fixed | Different condition |
| 4 | 0 | contrast | Same condition, changed selector |
| 5 | 42 | contrast | Recover the first observations, submission and score after intervening trials |

The **ordinary success fraction** divides fully verified trials by all five
scheduled attempts. Failure to start counts. An outstanding request blocks
later admissions, which also count as failures. There are no replacement
trials. These five sequential probes cannot estimate continuous availability,
multi-user capacity or uptime at a remote host.

## Separate lost-reply drill

A sixth ticket repeats the first case. After the simulated zero-load reading
commits, the transport deliberately discards the reply and raises an error
before returning it to the client. The harness closes the service, opens a
new service process, looks up the original key and verifies a single reading
and charge. Only then does it send the same key again to check idempotency.
The resumed policy must reproduce slot 1. This injected client-side failure
is excluded from ordinary timings and success counts. The [broker tests](QUEUE.md)
cover crashes and actions whose actual execution remains uncertain.

## Read the costs and failures

- `cold_status_wall_s` measures admission through the initial status reply.
  `wall_s` spans admission through receipt verification and child shutdown.
  The ordinary summary sums probe times, excluding report publication.
- `client_cpu_s` includes local policy, supervisor and verification work.
  `children_cpu_s` measures CPU seconds of reaped children during the slot,
  using operating-system accounting resolution. It is null on Windows.
- `peak_sampled_database_bytes` is the largest logical size of the main
  SQLite file sampled after an ordinary slot. It excludes temporary journals,
  filesystem allocation overhead and report files. The private database is
  disposable. Only the plan and summary with per-slot details remain.
- `simulated_cost_s` charges the [measurement menu](DIAGNOSIS.md). It does
  not measure wall time. Child startup can dominate this short rehearsal.
- `exchange_errors` counts failed client–service calls. An error at that
  boundary does not locate the root cause. `policy_errors` counts exceptions
  in the local decision callback. Inspect `failures_by_stage` and failed
  rows for the execution stage and error class. No tokens, raw tickets,
  session identifiers, exception messages or local paths belong in the report.

## Before scheduling a physical pilot

The [evaluation protocol](PROTOCOL.md) requires independent setup review,
reference records and a second operator. Define the supervised service
window, probe cadence, costs and treatment of downtime before enrollment.
Log each independent participant's consented use separately from automated
probes. Verify the hosting boundary, resets and calibration at execution.
Record actual operator time, equipment usage, replacement costs, missed
probes, cancellation and recovery outcomes. A successful local rehearsal
leaves all of those checks open.
