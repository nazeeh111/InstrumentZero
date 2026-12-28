# When load memory mimics sensor drift in a short spring experiment

[Read the paper](load-memory.pdf) · [LaTeX](main.tex) · [Source archive](load-memory-arxiv.tar.gz) · [Measurements and code](../../benchmarks/spring-v1/relaxation)

The first three zero-load readings can give exactly the same evidence for
two different explanations. Section 3 shows the equivalence. Section 4
uses the two gauges and a standard to separate the full mean responses.
The check can reject a one-step explanation under its assumptions.
The duration control illustrates why this alone cannot identify persistence.

The [specified study](../../docs/arena/RELAXATION.md) compared 12,800
simulation runs on 160 distinct apparatus draws. The [data snapshot](https://github.com/nazeeh111/InstrumentZero/tree/0105347d01769ac7db1b9775094c49876dbd1ac3/benchmarks/spring-v1/relaxation)
holds the original results. The [additional calculation](../../scripts/history_witness.py)
and [exploratory counts](../../benchmarks/spring-v1/relaxation/witness.json)
were developed after observing those results. No physical experiments,
independent human use or service availability are inferred.

## Verify the calculations

Run these commands at the repository root. The first two checks use
only Python's standard library. The tests need the development dependencies.

```sh
python scripts/check_relaxation.py
python scripts/history_witness.py --check benchmarks/spring-v1/relaxation/witness.json
python -m pytest -q tests/test_history_witness.py tests/test_arena_relaxation.py
```

The first script reconstructs the simulated observations without the policy
or sensor code. The second reads only the initial eight bracket observations
when computing each contrast. It uses the programmed response afterwards
to compare signs. The tests check that matched zero readings can coexist
with a different full-load contrast and verify its variance over all
256 sign combinations of eight independent errors. See the [study guide](../../benchmarks/spring-v1/relaxation)
for full policy regeneration.

## Rebuild from the submission bundle

```sh
python scripts/build_paper.py --paper load-memory --check
```

The archive contains a single self-contained `main.tex` with its
bibliography. See the [shared build instructions](../README.md#rebuild-from-the-bundle)
for dependencies and exact PDF checks. The manuscript is prepared for
submission. It has not been submitted to arXiv or independently peer reviewed.
