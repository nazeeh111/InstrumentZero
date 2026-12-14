# Which part of the recording supports the frequency?

Run `instrumentzero demo acoustic --export fork.zip` from the repository
root after [installation](../README.md#run-the-lab). This uses a recorded
example without activating a microphone. The command prints JSON. Choose
a new output path for each run.

## Read the recorded result

The recording lasts 27.2908125 s. The fit uses the samples in `[0, 480000)`,
the first 10 seconds at the declared 48 kHz. The default 200–1500 Hz search
returns **440.208162 Hz** on the retained recording. The 440 Hz label is a
nominal comparison. The assumed sample-clock standard deviation of 100 ppm
comes from the example specification. An independent clock calibration
would be needed to judge a frequency offset of this size.

| Disjoint time interval | Fitted frequency |
| --- | ---: |
| 0–2.5 s | 440.1837 Hz |
| 2.5–5 s | 440.2061 Hz |
| 5–7.5 s | 440.2204 Hz |
| 7.5–10 s | 440.2308 Hz |

These fits share the recording and its clock. Their sample standard
deviation, 0.02037 Hz, describes **within-clip variation**. It cannot
replace the independent observations used in a
[NIST Type A uncertainty evaluation](https://physics.nist.gov/cuu/Uncertainty/typea.html).
Frequency drift, the decaying amplitude and other sounds may all affect
the fitted values.

Open the Lab, select **Acoustic resonance** and load the example. The
shaded portion is the fit interval. Focus **Inspect the recording** and
use the arrow keys, Home or End to read the original sample ranges and
amplitude extrema. Each full bar on this recording spans 1,638 samples.
The final bar covers only the remaining samples. The first absolute peak
is at sample 1,925 with magnitude 0.779388. All amplitudes are relative.
Pressure conversion would require separate calibration.

## Check the processing choices

The fit uses the original [Hann periodogram](https://docs.scipy.org/doc/scipy/reference/generated/scipy.signal.periodogram.html)
to locate an interior frequency peak, then minimizes the residual of a
sine, cosine and offset at trial frequencies. The example uses an
anti-aliased sixfold reduction to 8 kHz, giving 0.1 Hz FFT bins over ten
seconds. Printing a refined estimate with additional digits does not
establish accuracy at that precision.

[Welch averaging](https://docs.scipy.org/doc/scipy/reference/generated/scipy.signal.welch.html)
combines periodograms across shorter segments. Here the long fit stays
separate from the shorter comparisons, so a changed window estimate can
be inspected directly. The [Audacity spectrum guide](https://manual.audacityteam.org/man/plot_spectrum.html)
illustrates the time and frequency resolution tradeoff.

The comparison rule tries four equally partitioned windows, then two
when the span or band is too short. Each must last at least 0.25 s and
the requested band must span at least four of its FFT bin widths. This
is a software guard, chosen to leave an interior search region. The
window count is fixed before fitting. A silent or unresolved window keeps
its index and failure reason. It cannot be replaced with a more favorable
window. At least two successful windows are necessary to compute their
sample standard deviation, and every planned window must succeed for the
comparison check to pass. Overall boundary peaks still fail the full fit.

Both the submitted source and the reduced analysis grid must support each
window. At 48 kHz, 23,999 samples fall short of two comparisons even if
the analysis grid rounds up to 4,000 samples. The
[polyphase filter](https://docs.scipy.org/doc/scipy/reference/generated/scipy.signal.resample_poly.html)
runs continuously over the full fit segment, so adjacent filtered samples
can share information. Each comparison also checks its unfiltered source
interval for silence. The sample ranges identify the input to this engine.
A browser import may have already downmixed or resampled the original file.
These within-clip comparisons cannot establish independent repeatability.

With the same fork, a 439.8–440.7 Hz search supports two five-second
windows and the same full estimate. A 440.1–440.3 Hz search cannot support
two comparisons. It returns an unreliable result with null window SD and
an unmet target. Inspect the full band and source before interpreting any
narrow search. The [600 controlled cases](NO_EQUIPMENT_VALIDATION.md)
include a clock-drift counterexample in which stationary tone checks pass
but the envelope often misses the reference.

## Trace the evidence

- [jmuehlhans's recording](https://commons.wikimedia.org/wiki/File:Tuning-fork-440Hz.ogg)
  is distributed under CC0. The [data receipt](../data/provenance.json)
  identifies the retained mono PCM derivative. Both example routes require
  1,309,959 signed 16-bit samples at 48 kHz and PCM SHA-256
  `fa104af7ff30f19022e2327f252fe90d3a55121a32036e41faf81204162ce82f`.
  WAV container metadata can vary. Reusing the exported specification also
  requires the same normalized samples and rate. The engine rechecks its
  verification notice before publishing a result or ZIP. It cannot verify
  arbitrary user-authored attribution. For other recordings, supply your own
  specification and WAV with `instrumentzero analyze`.
- [SciPy's WAV documentation](https://docs.scipy.org/doc/scipy/reference/generated/scipy.io.wavfile.read.html)
  specifies left-justified integer samples. The importer applies the
  correct scale to each channel before mono averaging. Opposite channel
  polarities can cancel. Inspect the source before downmixing.
- As in [BBC audiowaveform](https://github.com/bbc/audiowaveform/blob/master/doc/DataFormat.md),
  the preview summarizes a long signal using bins of minima and maxima.
  The spectrum and fit always use the signal path above. Reconstruct the
  full trace from `observations.json` in the export.
- Extract the ZIP to a fresh directory, install its `requirements.txt` in
  an isolated environment and run `python reproduce.py` there. The script
  checks the observation digest, specification digest and sample rate
  against `manifest.json` before writing the replay. This tests file
  consistency, without certifying the source or measuring a new signal.
- To regenerate the README figures from the verified recording, install
  the development extra and run `python scripts/plot_fork.py my-figures`
  from the checkout. Both plots use all 800 amplitude pairs, the fitted
  interval and disjoint window estimates from the same analysis.
