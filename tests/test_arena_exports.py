"""The Lab, local participant and supervisor should agree on replay without trusting saved results."""

import json
from copy import deepcopy
from pathlib import Path

import pytest

from instrumentzero.arena import trial
from instrumentzero.arena.client import Client, policy
from instrumentzero.arena.queue import Broker
from instrumentzero.arena.scenarios import scenario
from instrumentzero.arena.service import audit, dispatch, start_simulation
from instrumentzero.arena.verification import verify, verify_archive, verify_workspace
from instrumentzero.cli import main


@pytest.mark.parametrize("kind", ["rattle", "carryover", "standard", "mixed"])
def test_workspace_policy_and_supervisor_receipt_agree(tmp_path, kind):
    broker = Broker(tmp_path / "rig.sqlite")
    ticket = start_simulation(broker, seed=42, kind=kind)
    api = Client(ticket, transport=lambda auth, cmd: dispatch(broker, auth, cmd))
    state = api.play(policy("bracket"))
    row = audit(broker, ticket["session"])
    assert state["result"] == row["trial"]["result"]
    request = dict(
        kind=kind, policy="bracket", seed=42, finish=True, actions=[r["action"] for r in state["records"]]
    )
    reply = trial.studio(request)
    assert reply["records"] == state["records"] and reply["result"] == state["result"]
    file = dict(
        format="instrumentzero-arena-v2",
        evidence="simulation",
        choices=["bracket"] * len(state["records"]),
        prefill=False,
        request=request,
        response=reply,
    )
    assert verify_workspace(file)["score"] == verify(row, None)["score"]
    corrupt = deepcopy(file)
    corrupt["response"]["result"]["stiffness_n_m"] += 2
    with pytest.raises(ValueError):
        verify_workspace(corrupt)
    if request["actions"]:
        corrupt = deepcopy(file)
        corrupt["choices"][0] = "opening"
        with pytest.raises(ValueError):
            verify_workspace(corrupt)


def test_saved_cli_scores_and_unfinished_browser_replay(tmp_path):
    out = tmp_path / "trial.json"
    assert (
        main(["arena", "run", "--kind", "mixed", "--policy", "bracket", "--seed", "9", "--out", str(out)])
        == 0
    )
    assert main(["arena", "verify", str(out)]) == 0
    saved = json.loads(out.read_text())
    saved["result"]["score"] += 1
    out.write_text(json.dumps(saved))
    assert main(["arena", "verify", str(out)]) == 2
    request = dict(seed=42, policy="fixed", actions=["zero", "mid", "high", "reference"], finish=False)
    reply = trial.studio(request)
    reply.pop("kind")
    legacy = dict(
        format="instrumentzero-arena-v1",
        evidence="simulation",
        request=request,
        choices=["opening"] * 3 + ["manual"],
        prefill=True,
        response=reply,
    )
    assert verify_workspace(legacy)["score"] is None
    legacy["choices"][-1] = "fixed"
    with pytest.raises(ValueError):
        verify_workspace(legacy)


def test_blind_final_mixed_state_does_not_publish_conditions(tmp_path):
    broker = Broker(tmp_path / "slot.sqlite")
    ticket = start_simulation(broker, phase="final", kind="mixed")
    api = Client(ticket, transport=lambda a, c: dispatch(broker, a, c))
    final = api.play(policy("bracket"))
    assert final["status"] == "finished" and final["result"] is None
    assert all(k not in final for k in ("kind", "generator", "truth", "reference", "seed"))
    closed = audit(broker, ticket["session"])
    check = verify(closed, None)
    cfg = closed["trial"]["generator"]
    expected = trial.run_trial(scenario(cfg["seed"], "final", "mixed"), "bracket")
    assert expected["result"]["score"] == check["score"]
    assert expected["records"] == closed["trial"]["records"]


def test_replay_raw_force_check_rejects_edited_truth(tmp_path):
    out = tmp_path / "trial.json"
    root = Path(__file__).parents[1] / "data"
    assert main(["arena", "replay", "--data-dir", str(root), "--out", str(out)]) == 0
    result = json.loads(out.read_text())
    assert verify_archive(result, root)["diagnosis"] == "unresolved"
    result["recorded"]["reference_n"][0] += 0.1
    with pytest.raises(ValueError):
        verify_archive(result, root)


def test_public_comparisons_are_paired_and_verify_against_the_cli(tmp_path):
    out = tmp_path / "paired.json"
    assert main(["arena", "compare", "--seed", "42", "--kind", "mixed", "--out", str(out)]) == 0
    table = json.loads(out.read_bytes())
    assert [e["policy"] for e in table["comparisons"]] == list(trial.ALL_POLICIES)
    for row in table["comparisons"]:
        run = trial.run_trial(scenario(42, kind="mixed"), row["policy"])
        assert row["score"] == run["result"]["score"]
        assert row["actions"] == [r["action"] for r in run["records"]]
        assert row["spent_s"] == run["spent_s"] <= 60
    assert verify(table, None)["policies"] == len(trial.ALL_POLICIES)
    table["comparisons"][0]["score"] += 0.5
    with pytest.raises(ValueError):
        verify(table, None)


def test_invalid_web_payload_refused():
    for request in (
        dict(seed=1, kind="future", actions=[], policy="bracket", finish=True),
        dict(seed=1, kind="mixed", phase="final", actions=[], policy="bracket", finish=False),
    ):
        with pytest.raises(ValueError):
            trial.studio(request)
