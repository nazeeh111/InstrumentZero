# Research papers

1. [Spring diagnosis under an acquisition budget](spring-diagnosis.pdf) covers specimen, mount, sensor and model changes, the RATTLE comparison and a recorded force replay.
2. [When load memory mimics sensor drift](load-memory/load-memory.pdf) tests longer-lived effects and gives a condition under which a gauge and a standard can distinguish the mean responses. [Source and checks](load-memory/README.md)

## Separating spring compliance from support motion and optical drift under a measurement budget

[Read the paper](spring-diagnosis.pdf) · [LaTeX](main.tex) · [Source archive](spring-diagnosis-arxiv.tar.gz) · [Methods and evidence](../benchmarks/spring-v1/README.md)

This manuscript reports three simulated studies, a constrained numerical
experiment and a separate comparison using a public microsensor record.
The evidence behind the tables is pinned to
[98d99d3](https://github.com/nazeeh111/InstrumentZero/tree/98d99d3df29c880a6a547cbd2dbf988c2159b3cb/benchmarks/spring-v1).
The final measurement and mechanical alarm definitions are clarified in
Sections 5, 6 and 10. The [study guide](../benchmarks/spring-v1/README.md)
records where execution differed from the plans.

## Rebuild from the bundle

Use Python 3.11+ and pdfLaTeX with Latin Modern, AMS math and symbols,
booktabs, geometry, xcolor and hyperref. The submission archive contains
one top-level `main.tex` with its references embedded. It needs no external
figures, bibliography files, network calls or shell escape.

From the repository root, run

```sh
python scripts/build_paper.py --check
python scripts/build_paper.py --paper load-memory --check
```

Each command reads its shipped archive, compares the source byte for byte
with `main.tex` and runs pdfLaTeX three times in a temporary directory.
It fails on unresolved references, missing glyphs or overfull boxes. Use
`--check --exact` to compare PDF bytes with the same toolchain (the
checked-in PDF uses TeX Live 2026, pdfTeX 1.40.29). Other TeX versions
can produce different bytes. To replace both derived files after an
intentional source edit, omit `--check`.

For visual review, render all pages and inspect the equations, captions,
table boundaries, references and page breaks at reading size.

```sh
mkdir -p outputs/paper-review
pdftoppm -png -r 135 paper/spring-diagnosis.pdf outputs/paper-review/spring
pdftoppm -png -r 135 paper/load-memory/load-memory.pdf outputs/paper-review/history
```

The archive is prepared for submission. No submission, acceptance,
external peer review or physical validation is claimed.
