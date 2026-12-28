# Contributing

Start with a reproducible measurement or concrete failing case. Include the question, instruments, units, calibration, data license and expected behavior. Keep observations, simulations and proposed actions separate.

Install `python -m pip install -e '.[dev]'`, run `python -m pytest -q`, `python -m ruff check src tests scripts data/reproduce.py`, and `python data/reproduce.py`. HTTP tests use temporary loopback ports. Evaluations require fresh output directories and retained seeds/configuration.

## Contribute a spring policy

Try the [participant tutorial](docs/arena/CLIENT.md) on development seeds.
Start with the [standalone example](examples/arena/independent_policy.py)
or supply your own estimator. Keep policy code on the participant machine.
Use only the released readings and actions offered at that step. Never
read a hidden case or a published answer key to make a decision.

Include an example that abstains when gauges are unavailable. Test at least
one failed request or lost reply. Compare acquisition time, exact diagnosis,
interval coverage and errors on confident decisions. Report the seeds and
which part of the result is simulated. The public study sets can be used
for replay. Use fresh cases for a new held-out evaluation.

Run `python scripts/check_spring.py` to verify the published evidence.
Its checksums protect the [frozen study methods](benchmarks/spring-v1).
Keep those files recoverable. Develop changed policies as separate functions
and give new studies a distinct version. Never include a ticket, queue
database, private operator log or unpublished final draw in a pull request.

## Other useful contributions

- Calibrated camera fixtures: known loads, original frames, scale uncertainty and an independently measured reference.
- Camera/microphone acceptance: permission denial, stop, cancellation, lost markers and actual-device checks.
- Model-discrimination or nonlinear designs against strong equal-budget conventional protocols.
- One tested named instrument adapter with limits and device metadata.
- Accessibility improvements backed by real browser checks.

Never submit secrets, restricted datasets, private recordings, or simulations labeled real. Measurement fixtures need provenance and checksums. Report negative comparisons. Do not change a physical assumption just to improve a benchmark score.
