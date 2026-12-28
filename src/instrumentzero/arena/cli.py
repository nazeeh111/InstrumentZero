"""Command-line entry points for bounded diagnostic experiments."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from ..publication import publish
from . import commands
from .protocol import POLICIES
from .simulator import KINDS


def add_parser(sub):
    parser = sub.add_parser("arena", help="Diagnose a simulated spring or check an archived force recording")
    actions = parser.add_subparsers(dest="mode", required=True)
    commands.add_commands(actions)
    demo = actions.add_parser("run", help="Simulate a public development case")
    demo.add_argument("--policy", choices=POLICIES, default="contrast")
    demo.add_argument("--seed", type=int, default=42)
    demo.add_argument("--kind", choices=KINDS, default="standard")
    replay = actions.add_parser("replay", help="Predict held-out recorded force from raw capacitance")
    replay.add_argument("--data-dir", type=Path, default=Path("data"))
    physics = actions.add_parser("mechanics", help="Cross-check RATTLE against angular dynamics")
    physics.add_argument("--trajectory", action="store_true", help="Include all 1,001 simulated samples")
    for command in (demo, replay, physics):
        command.add_argument("--out", type=Path, help="Save JSON at a new path")


def run(args):
    if args.mode not in {"run", "replay", "mechanics"}:
        try:
            commands.execute(args)
        except sqlite3.Error as exc:
            raise ValueError(
                "Cannot access the trial database. Inspect stored state before retrying."
            ) from exc
        return 0
    if args.mode == "replay":
        from .recorded import replay

        result = replay(args.data_dir)
    elif args.mode == "mechanics":
        from .mechanics import trajectory, verify

        result = verify()
        if args.trajectory:
            result["trajectory"] = trajectory()
    else:
        from .simulator import make_case
        from .trial import run_trial

        case = make_case(args.seed, kind=args.kind)
        result = dict(
            source_kind="simulation",
            phase="development",
            seed=args.seed,
            kind=args.kind,
            **run_trial(case, args.policy),
        )
    encoded = json.dumps(result, indent=2, allow_nan=False)
    if args.out:
        publish(args.out, (encoded + "\n").encode())
        print(f"Saved {result['source_kind']} to {args.out}")
    else:
        print(encoded)
    return 0
