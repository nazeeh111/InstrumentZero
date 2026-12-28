# Compare an outside policy with the eight built-ins

An operator can grade a closed block of **final simulations** offline.
The participant runs the policy on their own computer using the
[client interface](CLIENT.md). The grader reads the operator's roster and
audit files. It never imports a participant program, opens the database,
contacts a service or operates equipment.

## Check one disclosed example

From the repository root with InstrumentZero installed, verify the
[example report](../../examples/arena/grade.json) against its
[one-session roster](../../examples/arena/roster.json).

~~~sh
instrumentzero arena grade --roster examples/arena/roster.json \
  examples/arena/closed-trial.json --check examples/arena/grade.json
~~~

This published submission used `bracket`. In `strata.all.policies`, the
`participant` and `bracket` rows agree on 58 charged seconds and 98.527452
utility points. This comparison checks that identical submissions receive the same
score. One example cannot establish an advantage. Omit both output options to print the full report.

## Grade a block

Before starting, record the planned case count, simulation kinds, policy
revision and stopping rule. Keep the operator's stores and tickets private.
Capture every public `session` from `arena start` in a JSON array of strings
in the planned order. Freeze the roster before looking at results.

This two-case rehearsal reserves separate stores so the operator can list
both session IDs before play. Run the following blocks in order
from the repository root. They create a private directory under `.arena`.

~~~sh
set -eu
umask 077
mkdir -p .arena
mkdir .arena/grade
for i in a b
do
  instrumentzero arena start --phase final --kind mixed \
    --store ".arena/grade/$i.sqlite" --ticket ".arena/grade/$i.ticket.json" \
    > ".arena/grade/$i.start.json"
done
python - <<'PY'
import json
from pathlib import Path

d = Path(".arena/grade")
ids = [json.loads((d / f"{i}.start.json").read_bytes())["session"] for i in ("a", "b")]
with (d / "roster.json").open("x", encoding="utf-8") as out:
    json.dump(ids, out)
PY
~~~

Only for this local rehearsal, run the repository's own example on each
store. With outside participants, skip this step and let their clients
finish through the [policy service](CLIENT.md). Give each client its own
ticket through a private channel. Keep database access on the operator side.

~~~sh
for i in a b
do
  python examples/arena/independent_policy.py \
    --local ".arena/grade/$i.sqlite" --ticket ".arena/grade/$i.ticket.json"
done
~~~

After the entire block closes, export each original receipt and compare.

~~~sh
for i in a b
do
  sid=$(python -c 'import json,sys; print(json.load(sys.stdin)["session"])' < ".arena/grade/$i.start.json")
  instrumentzero arena audit --store ".arena/grade/$i.sqlite" \
    --session="$sid" --out ".arena/grade/$i.audit.json"
done
instrumentzero arena grade --roster .arena/grade/roster.json \
  .arena/grade/a.audit.json .arena/grade/b.audit.json --out .arena/grade/report.json
instrumentzero arena grade --roster .arena/grade/roster.json \
  .arena/grade/a.audit.json .arena/grade/b.audit.json --check .arena/grade/report.json
~~~

**Keep missing, aborted and invalid trials as attrition.** Record their
counts and reasons privately and disclose attrition with any interpretation.
Never delete a roster entry, replace its draw or assign an invented score.
An incomplete block receives no grade. Reconcile a missing file from the
original store if possible. Preserve incident records separately.

Each roster must contain 1–512 distinct session IDs and fit in 32 KiB.
Supply exactly one completed, verified final simulation audit per ID, each
at most 128 KiB (64 MiB total at most). The grader rejects duplicate seeds
even across different simulation kinds, disputed or rejected claims,
supervised inputs and modified receipts that fail replay. The report lists
public session IDs and SHA-256 hashes of the exact audit bytes in roster
order. Audit argument order is immaterial. Preserve the original files
and software environment. `--check` recomputes the whole report and compares
its JSON values and types, ignoring object field order and whitespace.
The check limit is 512 KiB. `--out` always requires a new path.

## Read the comparison

The grader reconstructs each hidden apparatus from its final seed and kind.
Every built-in starts with empty records and the same 60-second allowance.
Noise is shared by action and occurrence, so two first zero readings use
the same random noise even at different steps. Time and prior loads can
still change their values. The participant row uses the frozen submission
and actual charges. See the [scoring rules](DIAGNOSIS.md).

`all` weights each case equally. `ordinary` contains the identifiable cases,
including nominal cases. `unresolved` contains observational twins, where
the correct response is to abstain and omit stiffness. Each group shows
its case count `n`, policy summaries and participant-minus-procedure
differences. A positive seconds difference means the participant spent
more time. Accuracy ties include both correct and both incorrect.

| Field | Interpretation |
|---|---|
| `accuracy`, `abstention_rate` | Correct decisions and unresolved answers, respectively, divided by all cases in the group |
| `false_confident_rate`, `error_if_confident` | Incorrect decisions at confidence ≥0.90 divided by all cases and by confident decisions, respectively |
| `estimate_yield` | Stiffness estimates divided by eligible cases. Twins are ineligible. |
| `covered_per_eligible`, `coverage` | Intervals containing latent stiffness divided by all eligible cases and by cases with estimates, respectively |
| `relative_rmse` | Square root of the average squared fractional stiffness error among eligible cases with estimates |
| `mean_seconds`, `mean_utility` | Mean seconds charged and mean score in points per case |

Rates are fractions. A zero denominator gives `null`. Small groups and
selective abstention can make conditional metrics misleading. Read them
alongside the counts and estimate yield. These are descriptive comparisons
on the supplied simulations. Replay cannot establish who ran a policy,
whether they used one unchanged policy, when the roster was fixed, or
whether cases were selected. The [study protocol](PROTOCOL.md) describes
the additional design and inference needed for a controlled study.
