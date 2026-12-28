# Operate a single supervised slot

**There is no physical validation or hosted session.** The working path
uses a simulator. The manual input path records observations from an
operator. A successful software check does not certify the apparatus,
the operator declarations or measurement independence.

## Before a session

Read the [experiment protocol](PROTOCOL.md) and [recovery procedure](QUEUE.md).
Use one private SQLite database per rig. Keep calibration files, setup review,
the schedule, raw independent references and private participant tickets
outside any shared directory. Decide on a service window in advance. Log
actual start and end times, maintenance, all scheduled sessions including
failures, resets, calibration interventions, operator time, host costs and
unavailability. Record consent and redistribution rights separately.

The supervisor assigns coded specimens and disjoint development and final
sessions. Use a different checker with a separately characterized torque
and angle reference, a common clock, and a written rule for unresolved
cases. Blind the participant to interventions and control observations.
After a rejected bracket, retain the rejection, avoid reusing a measurement,
and arrange a new blinded session. A second operator must repeat the
assembly, calibration and acquisition independently.

## Record an approved setup

For the simulator, follow the [client guide](CLIENT.md). To record external
observations, use the command below only after review by the local operator
and checker. There is no actuator endpoint. The command accepts a private
JSON file. All identifiers must be nonempty. Times are UTC epoch seconds.

~~~sh
instrumentzero arena start --phase final --setup setup.json --store .arena/rig.sqlite --ticket .arena/session.ticket.json
instrumentzero arena operator inspect --store .arena/rig.sqlite
~~~

The setup fields are listed below. Evidence identifiers should resolve in
the operator's private archive. They are declarations that software cannot
authenticate.

| Field | Content |
|---|---|
| rig_id, specimen_id | Opaque identifiers |
| operator_id, checker_id | Distinct operator and independent adjudicator |
| setup_review, intervention_log | Evidence identifiers |
| gauges | Boolean for availability of both differential gauges |
| force_limit_n | Exactly 0.8 for this menu, never inferred from the specimen |
| calibration | Object with version, valid_from, expires, evidence |
| reset | Object with at, zero_mm, span_mm, return_mm from a new unloaded, span, unloaded check |
| reference | Object with truth, stiffness_n_m, standard_uncertainty_n_m, instrument_id, method, raw_record |

Use the canonical labels from the client guide. A missing gauge pair requires
an unresolved label. The stiffness reference is still required to document
the specimen for later review. Its range is 25 to 250 N/m. The supervised
score compares with the declared point value. The reference uncertainty is
stored and **not** propagated into that exploratory score. Restrict numerical
comparisons to validated equipment and a separate uncertainty analysis.
The nominal menu, costs, error scales and [reset limits](QUEUE.md) are fixed
for this software experiment. Incompatible operating limits require a new
protocol before any acquisition.

## Execute or recover

1. Inspect the current trial. Confirm the claim key and actual calibration
   version. The request is a proposal until a supervisor claims it. An
   expired or mismatched version prevents the claim. A successful claim
   is a one-time state transition. If its response is lost, inspect again.
2. Independently confirm the apparatus condition and operating limits.
   Stop if the observation would be unsafe or the rig state is uncertain.
   Preserve the raw file and its session and key before reporting the
   observed action. Recheck cancellation and calibration before proceeding.
3. Record the receipt as JSON. It has exactly eight keys. Use session, key,
   action, calibration_version, captured_at, source, force_n and raw_mm.
   The source is the private raw record identifier. Supply four measured
   values in mm in the supported readout range of −4 to 25. A model
   revision has an empty list. The actual load must match the menu within
   0.001 N and remain within 0 to 0.8 N. Use null for force on a standard
   or revision. The nominal setting and measured load remain distinct.
   The built-in estimator assumes nominal load and the menu noise scales.
4. If disconnected, inspect the journal and preserved evidence. A lost
   reply is never grounds for another physical action. A late receipt
   or conflicting observation is quarantined. Wait for a supervisor to
   establish whether an effect occurred and record its disposition.

~~~sh
instrumentzero arena operator claim --store .arena/rig.sqlite --session=SID --key=KEY --version CAL
instrumentzero arena operator record --store .arena/rig.sqlite --session=SID --key=KEY --reading receipt.json
instrumentzero arena operator inspect --store .arena/rig.sqlite
~~~

When the worker has stopped and the state is uncertain, mark the request
with the incident reference. Inspect the journal before retrying any command.
Supplying `--session` to `inspect` checks that the same session is still active.
Use the equals sign as shown so an identifier beginning with a dash is
read as a value.

~~~sh
instrumentzero arena operator uncertain --store .arena/rig.sqlite --session=SID --key=KEY --evidence INCIDENT
instrumentzero arena operator inspect --store .arena/rig.sqlite --session=SID
~~~

If you recover a receipt that is missing from the journal, submit it with
`record`. Only `record` accepts `--reading`. An uncertain request stays
charged and the reading remains private until adjudication. After checking
the receipt and calibration, authorize release with a separate command.

~~~sh
instrumentzero arena operator record --store .arena/rig.sqlite --session=SID --key=KEY --reading recovered.json
instrumentzero arena operator reconcile --store .arena/rig.sqlite --session=SID --key=KEY --outcome completed --version CAL --evidence REVIEW
~~~

Use exactly one disposition. For either of the following alternatives,
omit both `--reading` and `--version` and retain the evidence reference.

* `--outcome not_executed` restores the charge only with positive evidence
  of no execution and no receipt. A missing reply alone is insufficient.
* `--outcome discarded` retains the charge and any quarantined receipt.
  Use it after making the rig quiescent. Never override an invalid receipt.

## Archive a closed session

To abandon the whole session, resolve any running or uncertain request first.
`abort` cancels any queued request and closes the session. It takes no request
key. Export the private journal to a fresh path after either abort or finish.

~~~sh
instrumentzero arena operator abort --session=SID --store .arena/rig.sqlite --evidence INCIDENT
instrumentzero arena audit --session=SID --store .arena/rig.sqlite --out .arena/SID.audit.json
~~~

Check the reported session and status. An aborted export uses
`instrumentzero.aborted-trial/1` and preserves the incident history with
no submission or score. It cannot pass `arena verify` as a completed trial.

A human still has to restore, unload, recheck calibration and bracket each
trial. Archive the full private audit, including calibration, interventions,
reset observations, timings and unresolved attempts. A rejected session
or unresolved incident is not a passing test.
