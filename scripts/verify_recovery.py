"""Reconstruct the aborted prefix and check it against the complete follow-up, offline."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "benchmarks/spring-v1"
KEYS = ("plan.json", "observations.jsonl.gz", "failed.json")


def document(root, name):
    return json.loads((root / name).read_text(encoding="utf8"))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check(root=ROOT):
    earlier, later = root / "bracket", root / "drift"
    pins = document(root, "recovery-sha256.json")
    required = {"bracket/manifest.json", "drift/manifest.json", "drift/recovery.json"}
    if set(pins) != required or any(digest(root / path) != pins[path] for path in required):
        raise ValueError("Recovery evidence has changed.")
    receipt = document(later, "recovery.json")
    prior = document(earlier, "manifest.json")
    for folder, names in ((earlier, KEYS), (later, ("plan.json", "observations.jsonl.gz", "results.json"))):
        manifest = document(folder, "manifest.json")
        if any(digest(folder / key) != manifest[key] for key in names):
            raise ValueError("Damaged study archive.")
    before, after = (document(folder, "plan.json") for folder in (earlier, later))
    if (
        not receipt["same_draw"]
        or prior != receipt["previous_manifest"]
        or receipt["previous_revision"] != before["revision"]
        or any(before[k] != after[k] for k in ("master_seed", "phase", "count", "schema"))
        or receipt["failed_position"] != document(earlier, "failed.json")
    ):
        raise ValueError("Recovery receipt does not match the draw.")
    changed = {k for k, v in before["source_sha256"].items() if after["source_sha256"].get(k) != v}
    if changed != {"scripts/bracket_study.py", "src/instrumentzero/arena/bracket.py"}:
        raise ValueError("Unexpected change in the recovered method.")
    with (
        gzip.open(earlier / "observations.jsonl.gz", "rb") as a,
        gzip.open(later / "observations.jsonl.gz", "rb") as b,
    ):
        count = 0
        for raw in a:
            if raw != b.readline():
                raise ValueError("Prefix differed before the failed variant.")
            count += 1
        failed = json.loads(b.readline())
        position = receipt["failed_position"]
        if count != receipt["verified_identical_prefix"] or (
            failed["block"],
            failed["stratum"],
            failed["replicate"],
        ) != (position["block"], position["stratum"], position["index"]):
            raise ValueError("Recovered variant in wrong position.")
    return dict(
        unchanged_prefix=count,
        failed_seed=failed["case"]["seed"],
        previous_revision=before["revision"],
        recovered_revision=after["revision"],
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=ROOT, type=Path)
    print(json.dumps(check(parser.parse_args().root), indent=2))
