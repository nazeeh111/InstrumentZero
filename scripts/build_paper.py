"""Package a self-contained pdflatex submission and compile the bundled source.

Use --check to validate the shipped archive without replacing either artifact.
Use --exact as well to compare PDF bytes when using the same TeX distribution.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import os
import re
import subprocess
import tarfile
import tempfile
from pathlib import Path

PAPER = Path(__file__).resolve().parents[1] / "paper"
PAPERS = {"spring-diagnosis": PAPER, "load-memory": PAPER / "load-memory"}


def bundle(source):
    stream = io.BytesIO()
    with gzip.GzipFile(mode="wb", fileobj=stream, mtime=0, filename="") as compressed:
        with tarfile.open(fileobj=compressed, mode="w", format=tarfile.USTAR_FORMAT) as package:
            info = tarfile.TarInfo("main.tex")
            info.size = len(source)
            info.mode = 0o644
            package.addfile(info, io.BytesIO(source))
    return stream.getvalue()


def unpack(payload):
    with tarfile.open(fileobj=io.BytesIO(payload), mode="r:gz") as package:
        files = package.getmembers()
        if len(files) != 1 or not files[0].isfile() or files[0].name != "main.tex":
            raise ValueError("Expected one self-contained main.tex in the submission root")
        return package.extractfile(files[0]).read()


def compile_bundle(payload):
    with tempfile.TemporaryDirectory(prefix="spring-paper-") as directory:
        root = Path(directory)
        (root / "main.tex").write_bytes(unpack(payload))
        for _ in range(3):
            p = subprocess.run(
                ["pdflatex", "-halt-on-error", "-interaction=nonstopmode", "-no-shell-escape", "main.tex"],
                cwd=root,
                env={**os.environ, "SOURCE_DATE_EPOCH": "1704067200", "FORCE_SOURCE_DATE": "1", "TZ": "UTC"},
                capture_output=True,
                text=True,
                errors="replace",
            )
            if p.returncode:
                raise SystemExit(p.stdout[-3500:] + p.stderr[-800:])
        log = (root / "main.log").read_text(errors="replace")
        issues = re.findall(
            r"^.*(?:Overfull \\[hv]box|LaTeX Warning:|Package \w+ Warning:|undefined references|"
            r"undefined citations|Missing character:).*$",
            log,
            re.M,
        )
        if issues:
            raise SystemExit("\n".join(issues))
        print(next(line for line in log.splitlines() if line.startswith("Output written on ")))
        return (root / "main.pdf").read_bytes()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--paper", choices=PAPERS, default="spring-diagnosis")
    parser.add_argument("--check", action="store_true", help="Check the committed source archive")
    parser.add_argument("--exact", action="store_true", help="Require PDF byte equality in check mode")
    args = parser.parse_args()
    if args.exact and not args.check:
        parser.error("--exact requires --check")
    directory = PAPERS[args.paper]
    archive = directory / (args.paper + "-arxiv.tar.gz")
    pdf = directory / (args.paper + ".pdf")
    source = (directory / "main.tex").read_bytes()
    payload = archive.read_bytes() if args.check else bundle(source)
    if unpack(payload) != source:
        source_path = (directory / "main.tex").relative_to(PAPER.parent)
        raise SystemExit(f"Bundled source differs from {source_path}")
    data = compile_bundle(payload)
    if args.check:
        if not pdf.is_file() or (args.exact and data != pdf.read_bytes()):
            raise SystemExit("Missing PDF or different build with --exact. Check TeX versions.")
    else:
        archive.write_bytes(payload)
        pdf.write_bytes(data)
    print("Bundle SHA-256", hashlib.sha256(payload).hexdigest())
    print("Rebuilt PDF SHA-256", hashlib.sha256(data).hexdigest())


if __name__ == "__main__":
    main()
