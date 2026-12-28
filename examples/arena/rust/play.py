"""Play a spring trial with a trusted, locally compiled Rust policy."""

import argparse
import json
import subprocess
from functools import partial
from pathlib import Path

from instrumentzero.arena.client import Client
from instrumentzero.arena.protocol import valid_number
from instrumentzero.arena.scoring import validate_submission
from instrumentzero.arena.transport import local

GRID = frozenset(("reference", "mount", "zero", "calibrate", "mid", "high"))


def request_line(records, choices):
    """Pass only distinct grid means and the offered subset of that grid."""
    means = {}
    for row in records:
        name, mm = row["action"], row["value_mm"]
        if name not in GRID or name in means or not valid_number(mm, -4, 25):
            raise ValueError("Expected one finite mean per observed grid setting.")
        means[name] = float(mm)
    tokens = [f"{name}={value}" for name, value in means.items()]
    tokens.extend(sorted(GRID.intersection(choices)))
    return (" ".join(tokens) + "\n").encode("ascii")


def decide(binary, records, choices):
    output = subprocess.run(
        [str(binary)],
        input=request_line(records, choices),
        stdout=subprocess.PIPE,
        env={},
        timeout=5,
        check=True,
    ).stdout
    if len(output) > 256 or not output.endswith(b"\n") or output.count(b"\n") != 1:
        raise ValueError("Expected one short policy reply.")
    match output[:-1].decode("ascii").split(" "):
        case [action] if action in GRID and action in choices:
            return action
        case ["unresolved"]:
            return dict(diagnosis="unresolved", confidence=0, stiffness_n_m=None, interval_n_m=None)
        case [cause, confidence, k, lo, hi]:
            answer = dict(
                diagnosis=cause,
                confidence=float(confidence),
                stiffness_n_m=float(k),
                interval_n_m=[float(lo), float(hi)],
            )
            validate_submission(answer)
            return answer
        case _:
            raise ValueError("Invalid policy reply or unavailable setting.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", required=True, type=Path)
    parser.add_argument("--ticket", required=True, type=Path)
    link = parser.add_mutually_exclusive_group(required=True)
    link.add_argument("--local", type=Path)
    link.add_argument("--url")
    args = parser.parse_args()
    policy = partial(decide, args.binary.resolve(strict=True))
    ticket = json.loads(args.ticket.read_text(encoding="utf-8"))
    if args.local:
        with local(args.local) as request:
            state = Client(ticket, transport=request).play(policy)
    else:
        state = Client(ticket, url=args.url).play(policy)
    print(json.dumps(state, indent=2))


if __name__ == "__main__":
    main()
