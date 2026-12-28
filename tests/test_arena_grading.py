"""Post-close operator grading uses only receipts and trusted replay code."""

import json
import math
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

import pytest

from instrumentzero.arena import grading, service, trial
from instrumentzero.arena.client import Client
from instrumentzero.arena.conditions import generate
from instrumentzero.arena.queue import Broker
from instrumentzero.arena.simulator import VERSION
from instrumentzero.cli import main

EXAMPLE = Path(__file__).parents[1] / "examples/arena/closed-trial.json"
ABSTAIN = dict(diagnosis="unresolved", confidence=0, stiffness_n_m=None, interval_n_m=None)


def save(path, obj):
    path.write_text(json.dumps(obj), encoding="utf-8")
    return path


def grade(roster, *paths):
    return main(["arena", "grade", "--roster", str(roster), *map(str, paths)])


def external(records, choices):
    # A deliberately overconfident direct estimate, independent of all eight procedures.
    if not records and "reference" not in choices:
        return ABSTAIN
    plan = ("zero", "mid", "high", "calibrate", "mount", "reference")
    if len(records) < len(plan):
        return plan[len(records)]
    k = 800 / records[-1]["value_mm"]
    return dict(diagnosis="nominal", confidence=0.9, stiffness_n_m=k, interval_n_m=[1, 1000])


def session(broker, seed, *, kind="standard", phase="final", decide=external):
    with patch.object(service.secrets, "randbelow", return_value=seed):
        ticket = service.start_simulation(broker, phase=phase, kind=kind)
    client = Client(ticket, transport=lambda auth, cmd: service.dispatch(broker, auth, cmd))
    state = client.play(decide)
    assert state["status"] == "finished"
    if phase == "final":
        assert state["result"] is None
    return service.audit(broker, ticket["session"])


def test_paired_grade_uses_the_same_hidden_final_cases(tmp_path, capsys):
    broker = Broker(tmp_path / "block.sqlite")
    receipts = [
        session(broker, 0),
        session(broker, 6),  # observational twins
        session(broker, 2, kind="relaxation", decide=lambda *_: ABSTAIN),
    ]
    ids = [r["trial"]["session"] for r in receipts]
    roster = save(tmp_path / "roster.json", ids)
    paths = [save(tmp_path / f"{i}.json", r) for i, r in enumerate(receipts)]
    assert grade(roster, *reversed(paths)) == 0
    report = json.loads(capsys.readouterr().out)
    assert [r["session"] for r in report["sessions"]] == ids
    assert all(set(r) == {"session", "audit_sha256"} for r in report["sessions"])
    body = json.dumps({k: v for k, v in report.items() if k != "sessions"})
    for private in ("token", "seed", "reference", "reset", "step-", "raw_mm", "jobs", "events", "evidence"):
        assert private not in body
    groups = report["strata"]
    block = groups["all"]
    assert block["n"] == 3 and groups["ordinary"]["n"] == 2 and groups["unresolved"]["n"] == 1
    participant = block["policies"]["participant"]
    assert participant["accuracy"] == participant["false_confident_rate"] == 1 / 3
    assert participant["abstentions"] == 2 and participant["mean_seconds"] == 44 / 3
    assert (
        participant["confident"] == participant["false_confident"] == participant["error_if_confident"] == 1
    )
    assert participant["eligible"] == 2 and participant["estimates"] == participant["covered"] == 1
    assert participant["estimate_yield"] == participant["covered_per_eligible"] == 0.5
    assert participant["coverage"] == 1
    assert participant["relative_rmse"] == pytest.approx(receipts[0]["trial"]["result"]["relative_error"])
    twin = groups["unresolved"]["policies"]["participant"]
    assert twin["accuracy"] == 1 and twin["eligible"] == 0
    assert all(twin[k] is None for k in ("estimate_yield", "coverage", "relative_rmse", "error_if_confident"))

    assert set(block["policies"]) == {"participant", *trial.ALL_POLICIES}
    assert len(trial.ALL_POLICIES) == 8
    for name in trial.ALL_POLICIES:
        replay = [
            trial.run_trial(generate(s, "final", k), name)
            for s, k in ((0, "standard"), (6, "standard"), (2, "relaxation"))
        ]
        baseline = block["policies"][name]
        assert baseline["mean_seconds"] == sum(r["spent_s"] for r in replay) / 3
        assert baseline["mean_utility"] == pytest.approx(sum(r["result"]["score"] for r in replay) / 3)
        errors = [r["result"]["relative_error"] for r in replay if r["result"]["relative_error"] is not None]
        if errors:
            assert baseline["relative_rmse"] == pytest.approx(
                math.sqrt(sum(x * x for x in errors) / len(errors))
            )
        diff = block["participant_minus_procedure"][name]
        assert diff["participant_only_correct"] == int(not replay[1]["result"]["correct"])
        assert diff["procedure_only_correct"] == sum(replay[i]["result"]["correct"] for i in (0, 2))
        assert diff["accuracy_difference"] == pytest.approx(participant["accuracy"] - baseline["accuracy"])
        assert diff["mean_utility_difference"] == pytest.approx(
            participant["mean_utility"] - baseline["mean_utility"], abs=2e-9
        )


def test_supplied_bracket_receipt_publication_and_replay(tmp_path):
    sid = json.loads(EXAMPLE.read_bytes())["trial"]["session"]
    roster = save(tmp_path / "roster.json", [sid])
    out = tmp_path / "report.json"
    assert grade(roster, EXAMPLE, "--out", out) == 0
    original = out.read_bytes()
    report = json.loads(original)
    policies = report["strata"]["all"]["policies"]
    assert policies["participant"] == policies["bracket"]
    assert policies["participant"]["mean_utility"] == 98.527452
    assert report["strata"]["unresolved"]["policies"]["fixed"]["accuracy"] is None
    assert grade(roster, EXAMPLE, "--out", out) == 2
    assert out.read_bytes() == original
    assert grade(roster, EXAMPLE, "--check", out) == 0
    different = tmp_path / "reformatted.json"
    different.write_bytes(EXAMPLE.read_bytes() + b"\n")
    assert grade(roster, different, "--check", out) == 2
    for replacement in (True, 2):
        report["strata"]["all"]["n"] = replacement
        assert grade(roster, EXAMPLE, "--check", save(out, report)) == 2
    out.write_bytes(b'{"x":0,"x":1}')
    assert grade(roster, EXAMPLE, "--check", out) == 2


def test_exact_roster_limits_and_strict_json(tmp_path):
    sid = json.loads(EXAMPLE.read_bytes())["trial"]["session"]
    roster = tmp_path / "roster.json"
    for obj in ([], {}, [sid, sid], [sid, "A" * 32], [None], [43], ["B" * 32], ["C" * 43], [sid + "\n"]):
        assert grade(save(roster, obj), EXAMPLE) == 2
    for raw in (b"", b"[NaN]", b'["\\ud800"]', b'[],"private":1', b" " * (grading.MAX_ROSTER + 1)):
        roster.write_bytes(raw)
        assert grade(roster, EXAMPLE) == 2
    assert grade(save(roster, [sid, "A" * 32]), EXAMPLE, EXAMPLE) == 2
    assert grade(save(roster, [sid]), EXAMPLE, EXAMPLE) == 2
    large = [f"{i:032d}" for i in range(grading.MAX_SESSIONS + 1)]
    assert grade(save(roster, large), *([EXAMPLE] * len(large))) == 2
    save(roster, [sid])
    bad = tmp_path / "bad.json"
    for raw in (b"", b'{"trial":0,"trial":1}', b" " * (grading.MAX_AUDIT + 1), b"[]", b"\xff"):
        bad.write_bytes(raw)
        assert grade(roster, bad) == 2
    for args in ([], [EXAMPLE, "--roster", roster], [EXAMPLE, "--out", bad, "--check", bad]):
        with pytest.raises(SystemExit):
            grade(roster, *args)


def test_duplicate_apparatus_across_kinds_and_unscoreable_trials(tmp_path, capsys):
    b = Broker(tmp_path / "private.sqlite")
    first = session(b, 0)
    repeat = session(b, 0, kind="mixed", decide=lambda *_: ABSTAIN)
    roster = tmp_path / "roster.json"
    files = [save(tmp_path / f"{i}.json", r) for i, r in enumerate((first, repeat))]
    assert grade(save(roster, [x["trial"]["session"] for x in (first, repeat)]), *files) == 2
    assert "Repeated apparatus seed" in capsys.readouterr().err

    development = session(b, 0, phase="development", decide=lambda *_: ABSTAIN)
    ticket = service.start_simulation(b, phase="final")
    b.abort(ticket["session"], "private-note")
    aborted = service.audit(b, ticket["session"])

    ticket = service.start_simulation(b, phase="final")
    sid, owner = ticket["session"], service.owner_id(ticket["token"])
    b.submit(sid, owner, "step", "zero")
    b.claim(sid, "step", VERSION)
    b.uncertain(sid, "step", "private-note")
    b.reconcile(sid, "step", "private-note", outcome="not_executed")
    b.finish(sid, owner, ABSTAIN)
    incident = service.audit(b, sid)
    assert service.verify_receipt(incident)["verified"]

    supervised, forged = deepcopy(first), deepcopy(first)
    supervised["trial"]["source_kind"] = "supervised input"
    forged["trial"]["result"]["score"] += 1
    out = tmp_path / "no-partial-report.json"
    for bad in (development, aborted, incident, supervised, forged, dict(first, evidence="private-note")):
        save(roster, [bad["trial"]["session"]])
        assert grade(roster, save(files[1], bad), "--out", out) == 2
        assert not out.exists()
        captured = capsys.readouterr()
        assert not captured.out and "private-note" not in captured.err
