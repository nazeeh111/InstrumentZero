"""Local operator and participant commands. No participant code runs in the service."""

from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from ..publication import publish
from . import operator
from .client import Client, policy
from .protocol import POLICIES
from .queue import Broker
from .service import audit, start_simulation, verify_receipt
from .simulator import KINDS
from .transport import encode, local, parse, serve


def add_commands(actions):
    demo = actions.add_parser("demo", help="Run a client through two independent simulation resets")
    start = actions.add_parser("start", help="Reserve one trial and issue a private participant ticket")
    server = actions.add_parser("serve", help="Run a bounded JSON service on loopback or standard input")
    play = actions.add_parser("play", help="Run or resume a policy locally with a participant ticket")
    send = actions.add_parser("send", help="Send one JSON command, such as a status or cancellation")
    op = actions.add_parser("operator", help="Inspect, claim or reconcile a supervised request locally")
    export = actions.add_parser("audit", help="Export one closed trial from the supervisor database")
    verify = actions.add_parser("verify", help="Check a simulation receipt and reproduce its score")
    for p in (start, server, op, export):
        p.add_argument("--store", type=Path, required=True)
    for p in (demo, start):
        p.add_argument("--kind", choices=KINDS, default="standard")
        p.add_argument("--seed", type=int, default=42 if p is demo else None)
    for p in (start, play, send):
        p.add_argument("--ticket", type=Path, required=True)
    for p in (play, send):
        link = p.add_mutually_exclusive_group(required=True)
        link.add_argument("--url", help="HTTPS origin or http://127.0.0.1:8766")
        link.add_argument(
            "--local", type=Path, help="Local demonstration only. Launch service over pipes with this store."
        )
    for p in (demo, play):
        p.add_argument("--policy", choices=POLICIES, default="contrast")
    start.add_argument("--phase", choices=["development", "final"], default="development")
    start.add_argument(
        "--setup",
        type=Path,
        help="Explicit operator input mode. Read a private setup JSON instead of simulating.",
    )
    server.add_argument("--stdio", action="store_true")
    server.add_argument("--port", type=int, default=8766)
    play.add_argument("--wait-s", type=int, default=0, help="Maximum seconds to poll pending work")
    send.add_argument("command_json", help="Participant command as JSON. Do not include your ticket.")
    op.add_argument("operation", choices=["inspect", "claim", "record", "uncertain", "reconcile", "abort"])
    op.add_argument("--session")
    op.add_argument("--key")
    op.add_argument("--version")
    op.add_argument("--reading", type=Path)
    op.add_argument("--evidence")
    op.add_argument("--outcome", choices=["discarded", "not_executed", "completed"])
    export.add_argument("--session", required=True)
    verify.add_argument("file", type=Path)
    for p in (demo, play, send, export):
        p.add_argument("--out", type=Path, required=p is export)


def _load(path, limit=65536):
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError("Input exceeds the size limit.")
    return parse(data)


def _issue(args):
    if args.ticket.exists() or args.ticket.is_symlink() or not args.ticket.parent.is_dir():
        raise ValueError("Use a fresh ticket path in an existing private directory.")
    if args.setup and (args.seed is not None or args.kind != "standard"):
        raise ValueError("Do not mix a supervised setup with a simulation.")
    broker = Broker(args.store)
    if args.setup:
        ticket = operator.start_supervised(broker, args.phase, _load(args.setup))
    else:
        ticket = start_simulation(broker, phase=args.phase, seed=args.seed, kind=args.kind)
    try:
        publish(args.ticket, encode(ticket))
    except OSError:
        broker.abort(ticket["session"], "Ticket could not be published.")
        raise
    return dict(
        session=ticket["session"],
        phase=args.phase,
        source_kind="supervised input" if args.setup else "simulation",
        ticket_written=True,
    )


def _client(args):
    ticket = _load(args.ticket, 1024)

    def execute(client):
        if args.mode == "send":
            return client.command(parse(args.command_json.encode()))
        if not 0 <= args.wait_s <= 3600:
            raise ValueError("Polling time must be between 0 and 3600 seconds.")
        return client.play(policy(args.policy), wait_s=args.wait_s)

    if args.url:
        return execute(Client(ticket, url=args.url))
    with local(args.local) as request:
        return execute(Client(ticket, transport=request))


def _operator(args, broker):
    sid, key = args.session, args.key
    if args.operation == "inspect":
        t = broker.current()
        if not t:
            return {"active": False}
        return dict(
            active=True,
            session=t["id"],
            phase=t["phase"],
            mode=t["context"]["mode"],
            calibration=t["calibration"],
            spent_s=t["spent_s"],
            pending=t["pending"],
            jobs=broker.jobs(t["id"]),
        )
    if args.operation == "abort":
        broker.abort(sid, args.evidence)
        return {"session": sid, "status": "aborted"}
    if args.operation == "claim":
        return operator.claim(broker, sid, key, args.version)
    if args.operation == "record":
        if not args.reading:
            raise ValueError("Supply --reading with a receipt.")
        return operator.record(broker, sid, key, _load(args.reading, 8192))
    if args.operation == "uncertain":
        return broker.uncertain(sid, key, args.evidence)
    return broker.reconcile(sid, key, args.evidence, outcome=args.outcome, version=args.version)


def demo(seed, kind, name):
    """Exercise the durable broker, immutable scoring and a fresh reset over real pipes."""
    checks = []
    with TemporaryDirectory(prefix="instrumentzero-demo-") as tmp:
        store = Path(tmp) / "simulation.sqlite"
        for _ in range(2):
            broker = Broker(store)
            ticket = start_simulation(broker, seed=seed, kind=kind)
            with local(store) as request:
                state = Client(ticket, transport=request).play(policy(name))
            receipt = audit(broker, ticket["session"])
            check = verify_receipt(receipt)
            if state["result"] != receipt["trial"]["result"]:
                raise ValueError("Client and supervisor scores differ.")
            checks.append(dict(verified=check, receipt=receipt))
    a, b = (c["receipt"]["trial"] for c in checks)
    if a["session"] == b["session"] or any(
        a[k] != b[k] for k in ("records", "submission", "result", "spent_s")
    ):
        raise ValueError("Fresh reset did not reproduce the original trial.")
    return dict(
        source_kind="simulation",
        seed=seed,
        policy=name,
        kind=kind,
        matched_after_reset=True,
        summary=checks[0]["verified"],
        runs=checks,
    )


def execute(args):
    if getattr(args, "out", None) and (
        args.out.exists() or args.out.is_symlink() or not args.out.parent.is_dir()
    ):
        raise ValueError("Choose a fresh output path in an existing directory before running the client.")
    if args.mode == "serve":
        if not 1 <= args.port <= 65535:
            raise ValueError("Choose a port between 1 and 65535.")
        serve(args.store, args.port, args.stdio)
        return
    if args.mode == "start":
        result = _issue(args)
    elif args.mode == "demo":
        result = demo(args.seed, args.kind, args.policy)
    elif args.mode in ("play", "send"):
        result = _client(args)
    elif args.mode == "verify":
        try:
            payload = _load(args.file, 8 * 1024 * 1024)
            if "runs" in payload:
                if len(payload["runs"]) != 2:
                    raise ValueError("A reset demonstration requires two runs.")
                reports = [verify_receipt(c["receipt"]) for c in payload["runs"]]
                first, second = (c["receipt"]["trial"] for c in payload["runs"])
                if (
                    reports[0] != reports[1]
                    or first["records"] != second["records"]
                    or first["submission"] != second["submission"]
                    or first["session"] == second["session"]
                    or first["generator"] != second["generator"]
                    or first["generator"]["seed"] != payload["seed"]
                    or first["generator"]["kind"] != payload["kind"]
                    or payload["runs"][0]["receipt"]["events"][-1]["at"]
                    >= payload["runs"][1]["receipt"]["reset"]["at"]
                    or payload["summary"] != reports[0]
                    or not payload["matched_after_reset"]
                    or any(c["verified"] != reports[0] for c in payload["runs"])
                ):
                    raise ValueError("Reset replay mismatch.")
                result = dict(**reports[0], matched_after_reset=True)
            else:
                result = verify_receipt(payload)
        except (KeyError, TypeError, IndexError, AttributeError) as exc:
            raise ValueError("Malformed trial receipt.") from exc
    else:
        if not args.store.is_file():
            raise ValueError("No existing trial database.")
        broker = Broker(args.store)
        result = audit(broker, args.session) if args.mode == "audit" else _operator(args, broker)
    if getattr(args, "out", None):
        publish(args.out, encode(result) + b"\n")
    if args.mode == "demo":
        result = {k: v for k, v in result.items() if k != "runs"}
    elif args.mode == "audit":
        result = {"saved": True, "session": args.session, "source_kind": result["trial"]["source_kind"]}
    print(json.dumps(result, allow_nan=False, indent=2))
