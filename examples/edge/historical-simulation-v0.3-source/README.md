# Historical simulation input snapshots

The original six files are byte-for-byte copies from public commit `331272ebe5a86248322fc13ee0fb5e6f4b31fe10`. Four additional frozen inputs (the estimator, simulation pipeline, Edge HTML and Edge JavaScript) are copied from public commit `9fd79199baf804e2886133e345887b41fd07719c`. Their SHA-256 digests match the original plan. The Edge CLI is copied from public commit `0ae1e1beedca0275f1ed4dc999f649887b4e8b63` and matches the same original plan. The restored file `src/instrumentzero/web/app.js`, is shared with `examples/acquisition-acceptance-v0.2/source-snapshot/app.js`. Every snapshot is checked against the unchanged historical simulation plan before use. The replay is a mixed historical-input overlay on the current checkout, not an exact checkout of the historical commit. Existing simulation plans and receipts remain unchanged.

The acoustic estimator, examples and evidence exporter are preserved from
commit `7d69d77655afcb33dfbaf11dfd6287b1ef492262`. All three match the
original plan's SHA-256 digests. The estimator also matches the retained
[v0.2 acoustic study](../../acoustic-acceptance-v0.2/results.json). Current
Lab changes leave those archived comparisons and their acceptance rules intact.

The stiffness engine and recorded replay are copied byte for byte from
[d918992](https://github.com/nazeeh111/InstrumentZero/commit/d9189926c60aeca2cdee7bd5bda957ce4bcc2575)
before the change to direct SciPy survival functions. The replay source also
matches the [original recorded comparison](../../replay-validation/comparison.json).
