# Recover a measurement after a disconnect

The [broker](../../src/instrumentzero/arena/queue.py) records one active trial and one outstanding request per SQLite file. Only the supervisor may read the file. A participant runs a policy locally and submits an action name and a stable request key through the service. The service owns the menu, clock, trial identity and calibration.

**A running request may already have changed the apparatus.** On restart, open the same file, inspect `current()` and check the external receipt for the trial and request key. Never repeat the measurement just because no reply arrived. A successful new `claim` is the only transition that authorizes dispatch. The broker has no instrument driver. Software tests exercise durable receipts and concurrent workers. A person would still need to verify an actual apparatus, its interlocks, specimen, calibration and physical reset.

## What to do next

| State in `get(sid, owner, key)` | Supervisor action | Budget |
|---|---|---|
| `queued` | Check actual calibration immediately before dispatch. Claim once, or cancel before dispatch. | No debit |
| `running` | Check the worker and instrument log. If the outcome is unclear, stop the worker and call `uncertain`. | Debited at claim |
| `uncertain` | Keep the rig reserved. Collect independent evidence and reconcile below. | Debit held |
| `completed` | Read the saved observation. An identical receipt can be acknowledged again. | Charged |
| `cancelled` | No dispatch was authorized. A later attempt needs a new key. | No debit |
| `discarded` | Keep the failed attempt and any receipt in the audit record. No observation reaches inference. | Charged |
| `not_executed` | A supervisor verified that no action occurred. A later attempt needs a new key. | Refunded |

A repeated `submit` with the same trial, owner, key and action returns the existing row. Changing the action under that key fails. Reuse a key only for a retry of the original request. At most 64 distinct requests are recorded per trial, including cancellations. At most one `revise` action can be charged. Each charged request consumes its declared acquisition cost in seconds. Actual queue, start and end times are separate epoch timestamps. An unresolved request can have no end time.

## Reconcile with evidence

1. Stop further work. Verify the executor cannot still act. Check the retained instrument or worker log with the trial and request key. A disconnect alone does not prove non-execution.
2. Call `uncertain(sid, key, reason)` for an abandoned running request. A participant cancellation after claim also enters this state. A valid late `complete` receipt remains quarantined until adjudication. If completion committed before cancellation, its observation stays immutable.
3. Use `reconcile(sid, key, evidence, outcome=...)` with a short pointer to the actual receipt or incident report. For `completed`, pass the verified `version` and, if absent from the database, the recovered `record`. Only a matching observation under valid calibration can enter inference. Use `not_executed` solely with proof of non-execution and no recorded receipt. Otherwise choose `discarded` after verifying the rig is quiescent. If the executor may still act, leave the request uncertain.
4. Read back `jobs(sid)`, `events(sid)` and the session before authorizing new work. Never override the first receipt. Conflicting receipts and new receipts after adjudication are refused. Preserve those externally and suspend the rig for investigation. A human must assess the evidence. The broker cannot verify an external log or guarantee exactly one physical effect.

A rejected claim stays queued. Calibration is checked at trial start, claim and receipt, and again before releasing an uncertain observation. The version must match and the epoch must fall in `[valid_from, expires)`. Clock regression blocks new work and release within a trial. Cancellation and receipt capture still work during a clock problem. A previously invalid receipt cannot become valid by waiting. Address the clock fault, discard any unusable capture and begin a fresh calibrated session when needed.

## Open and close a trial

Create a private, local database for each rig. Pin its path. On a restart, verify the existing file before constructing `Broker(path)`, since the constructor can initialize a new database. Subsequent calls fail if the file disappears. The broker checks its SQLite application identifier and schema version. It performs no automatic upgrade. Keep participant credentials out of the database. Filter responses explicitly because supervisor snapshots include private case metadata and pending receipts.

Call `start(owner, phase, context, calibration, reset, costs, budget_s=60)`. Use an opaque owner alias, a separate trial for each `development` or `final` session, and context mode `simulated` or `supervised`. The service must keep evaluation conditions and independent scoring references hidden. A phase label alone cannot ensure blinding. The supervisor validates observations against the [measurement contract](../../src/instrumentzero/arena/protocol.py), including actual load, units, range and uncertainty. The broker checks action identity, calibration, supplied cost and JSON bounds. Records are limited to 64 KiB of serialized JSON. Preserve larger raw captures separately with their digest and provenance.

Before every new session, record unloaded zero, the 10 mm standard and the unloaded return. Each reset must follow the preceding release, use the current calibration, and be at most 300 seconds old. These are provisional simulator acceptance limits in millimetres, not verified tolerances for a physical rig.

| Check | Maximum absolute difference |
|---|---:|
| Zero or unloaded return from 0 | 0.08 |
| Standard reading minus zero from 10 | 0.12 |
| Unloaded return from initial zero | 0.06 |
| Change in zero or standard reading from previous accepted reset | 0.10 |

Use `finish(sid, owner, submission)` to freeze a diagnosis. An identical submission can be read back safely. `abort(sid, reason)` can cancel a queued request. Neither operation releases a running or uncertain request. Preserve the database for review, including failed jobs and calibration versions. Use event IDs for ordering, especially if the host clock changed.

## Archive and check a closed trial

Run `instrumentzero arena audit --store .arena/rig.sqlite --session SID --out .arena/audit.json` with a fresh private output path. The export omits the participant token and owner digest. Keep it private because it can include simulator settings, operator declarations, quarantined readings and incident references. A stopped trial has schema `instrumentzero.aborted-trial/1`, status `aborted` and null submission and result. Its journal retains the abort reason and any cancellation of queued work. Active trials cannot be exported.

For a finished simulation, `instrumentzero arena verify .arena/audit.json` checks the request order, claims, timing, disposition evidence, charges and closed menu. It regenerates each scored reading and the result. A recorded observation can never accompany a refund. After an interruption, the original capture time can precede the supervisor's decision. The journal records both times.

Replay checks internal consistency. It cannot authenticate an incident reference, a discarded reading or the authorship of the file. Preserve the original database and external logs for that review. Aborted and supervised audits do not produce a verified simulation score.

## Try recovery without equipment

This example writes a disposable SQLite file and supplies a **simulated** receipt. The worker loses its acknowledgment after obtaining a reading. The supervisor recovers the single receipt and checks that only one charge exists.

```python
from pathlib import Path
from tempfile import TemporaryDirectory
from time import time

from instrumentzero.arena.protocol import MENU, observation
from instrumentzero.arena.queue import Broker

with TemporaryDirectory() as directory:
    path = Path(directory) / "demo.sqlite"
    broker = Broker(path)
    now = time()
    calibration = {"version": "sim-1", "valid_from": now - 1, "expires": now + 600}
    reset = {"at": now, "zero_mm": 0, "span_mm": 10, "return_mm": 0}
    costs = {action: setting.cost_s for action, setting in MENU.items()}
    sid = broker.start("demo", "development", {"mode": "simulated"}, calibration, reset, costs)
    broker.submit(sid, "demo", "r1", "high")
    broker.claim(sid, "r1", "sim-1")
    recovered = observation("high", 10.79, 0)

    resumed = Broker(path)
    assert resumed.current()["pending"]["status"] == "running"
    resumed.uncertain(sid, "r1", "Simulated worker stopped before acknowledgment")
    resumed.reconcile(sid, "r1", "Simulated receipt r1", outcome="completed",
                      version="sim-1", record=recovered)
    trial = resumed.finish(sid, "demo", {"diagnosis": "unresolved"})
    assert trial["records"] == [recovered] and trial["spent_s"] == costs["high"]
    assert len(resumed.jobs(sid)) == 1 and resumed.current() is None
```

Run `python -m pytest -q tests/test_arena_queue.py` for the [restart, race and failure tests](../../tests/test_arena_queue.py). They use temporary local SQLite files and simulated observations. One test writes and flushes a receipt in a separate process that exits before reporting completion.
