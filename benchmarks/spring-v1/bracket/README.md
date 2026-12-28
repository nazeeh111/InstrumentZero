# Interrupted follow-up draw

Keep this directory as the failure record, outside the analysis denominator.
At commit [ad1d068](https://github.com/nazeeh111/InstrumentZero/commit/ad1d06875cfd8a8ffce4cf49043d0fefc3aa3c0c)
the first 1,067 variants were saved. On the next case the sum of posterior
weights for a single diagnosis was 1.0000000000000002. The strict submission
validator refused it. The generator, observation law and decision thresholds
were left unchanged. The estimator now clamps posterior sums within
$10^{-12}$ of a valid probability, rejecting larger numerical excursions.

The retry uses the same master seed and checks equality of all 1,067
completed rows as structured data. To repeat it, run from the checkout

~~~sh
python scripts/bracket_study.py --final outputs/recovered --recover benchmarks/spring-v1/bracket
~~~

The [plan](plan.json), [failure position](failed.json) and
[partial observations](observations.jsonl.gz) are retained for inspection.
This incomplete prefix must not be counted again in addition to the recovered draw.
