"""Recorded and deliberate live-capture audio, without device access from Python."""
from __future__ import annotations

import hashlib
from dataclasses import asdict
from pathlib import Path

import numpy as np
from scipy import optimize, signal
from scipy.io import wavfile

from .engine import compile_experiment, digest, reference_comparison
from .spec import MeasurementError, MeasurementSpec, finite

# data/provenance.json pins the decoded PCM, independent of WAV metadata chunks.
FORK_PCM_SHA256 = "fa104af7ff30f19022e2327f252fe90d3a55121a32036e41faf81204162ce82f"
FORK_RATE = 48000
FORK_SAMPLES = 1309959
FORK_VERIFICATION = f"Verified {FORK_SAMPLES} mono PCM16 samples at {FORK_RATE} Hz, SHA-256 {FORK_PCM_SHA256}."


def _check_fork_notice(spec: MeasurementSpec, y: np.ndarray, rate: float) -> None:
    """Recheck the built-in claim even when a user reopens an exported spec."""
    if not any(FORK_VERIFICATION in item["modifications"] for item in spec.source_attribution):
        return
    mismatch = ("The verified tuning fork notice requires the exact example samples and sample rate. "
                "Supply your own acoustic specification and source notice for a different recording.")
    if len(y) != FORK_SAMPLES or rate != FORK_RATE:
        raise MeasurementError(mismatch)
    scaled = y * 32768
    pcm = scaled.astype("<i2")
    # Never round a changed normalized observation back to the original PCM.
    if not np.array_equal(scaled, pcm) or hashlib.sha256(pcm.tobytes()).hexdigest() != FORK_PCM_SHA256:
        raise MeasurementError(mismatch)


def load_wav(path: str | Path) -> tuple[np.ndarray, float]:
    try:
        rate, raw = wavfile.read(path)
    except (ValueError, OSError) as exc:
        raise MeasurementError("Use an uncompressed PCM or float WAV recording.") from exc
    samples = raw.astype(float)
    if np.issubdtype(raw.dtype, np.integer):
        # SciPy left-justifies signed PCM. Unsigned 8-bit PCM centers on 128.
        scale = 2 ** (np.iinfo(raw.dtype).bits - 1)
        if np.issubdtype(raw.dtype, np.unsignedinteger):
            samples -= scale
        samples /= scale
    if samples.ndim > 1:
        samples = np.mean(samples, axis=1)
    return samples, float(rate)


def _estimate(y: np.ndarray, rate: float, low: float, high: float) -> tuple[float, np.ndarray, np.ndarray]:
    frequencies, power = signal.periodogram(y, rate, window="hann", detrend="constant")
    valid = (frequencies >= low) & (frequencies <= high)
    if np.count_nonzero(valid) < 3:
        raise MeasurementError("Recording is too short to resolve the selected frequency band.")
    indices = np.where(valid)[0]
    peak = indices[np.argmax(power[valid])]
    if peak in {indices[0], indices[-1]}:
        raise MeasurementError("The strongest in-band peak is at the search boundary. Expand the frequency "
                               "band or record a source with a resolvable in-band resonance.")
    initial = frequencies[peak]
    width = rate / len(y)
    t = np.arange(len(y)) / rate
    # Variable projection: linear sine/cosine/offset coefficients at each candidate frequency.
    def loss(f: float) -> float:
        basis = np.column_stack((np.cos(2 * np.pi * f * t), np.sin(2 * np.pi * f * t), np.ones(len(t))))
        beta = np.linalg.lstsq(basis, y, rcond=None)[0]
        return float(np.sum((y - basis @ beta) ** 2))
    fit = optimize.minimize_scalar(loss, bounds=(max(low, initial - width), min(high, initial + width)),
                                   method="bounded", options={"xatol": 1e-8})
    if not fit.success:
        raise MeasurementError("Frequency refinement did not converge.")
    return float(fit.x), frequencies, power


def _comparison_windows(source, source_rate, origin, filtered, rate, low, high):
    """Require actual support at both rates before trying a local fit."""
    def supported(count):
        for samples, hz in ((source, source_rate), (filtered, rate)):
            shortest = len(samples) // count
            if shortest < .25 * hz or (high - low) * shortest < 4 * hz:
                return False
        return True

    count = next((n for n in (4, 2) if supported(n)), 0)
    if not count:
        return []
    comparisons = []
    offset = 0
    pieces = zip(np.array_split(source, count), np.array_split(filtered, count), strict=True)
    for i, (raw, part) in enumerate(pieces):
        item = {"index": i, "frequency_hz": None, "source_sample_range": [origin, origin + len(raw)],
                "analysis_sample_range": [offset, offset + len(part)]}
        try:
            # The continuous anti-alias filter may carry neighbouring energy
            # into a silent source interval. It cannot supply missing evidence.
            if np.std(raw) <= 1e-7 or np.std(part) <= 1e-7:
                raise MeasurementError("The comparison window is silent or constant.")
            item["frequency_hz"], _, _ = _estimate(part, rate, low, high)
        except MeasurementError as error:
            item["reason"] = str(error)
        comparisons.append(item)
        origin += len(raw)
        offset += len(part)
    return comparisons


def _waveform(y, rate):
    """Bound the preview without omitting peaks between plotted samples."""
    if len(y) <= 1600:
        step = 1
        indices = np.arange(len(y))
    else:
        step = (len(y) + 799) // 800
        pairs = []
        for start in range(0, len(y), step):
            samples = y[start:start + step]
            # One pair per bucket in time order, retaining the exact source times.
            first, last = sorted((int(samples.argmin()), int(samples.argmax())))
            pairs.extend((start + first, start + last))
        indices = np.asarray(pairs)
    return {"time_s": (indices / rate).tolist(), "amplitude": y[indices].tolist(),
            "representation": "min_max_pairs" if step > 1 else "samples",
            "samples_per_bucket": step, "peak_sample": int(np.abs(y).argmax())}


def analyze_audio(spec: MeasurementSpec | dict, samples: list[float] | np.ndarray,
                  sample_rate_hz: float) -> dict:
    s = MeasurementSpec.parse(spec)
    if s.domain != "acoustic":
        raise MeasurementError("Audio requires an acoustic specification.")
    rate = finite(sample_rate_hz, "sample_rate_hz", 100, 384000)
    if s.max_frequency_hz >= rate / 2:
        raise MeasurementError("The frequency band must remain strictly below half the sample rate (Nyquist).")
    clock = s.calibration.sample_clock_relative_sd
    if clock is None:
        raise MeasurementError("Supply sample_clock_relative_sd; a nominal rate is not a clock calibration.")
    try:
        y = np.asarray(samples, dtype=float)
    except (ValueError, TypeError) as exc:
        raise MeasurementError("Audio samples must be a flat array of finite amplitudes.") from exc
    if y.ndim != 1 or len(y) < rate * .25 or len(y) > 2_000_000 or not np.isfinite(y).all():
        raise MeasurementError("Provide 0.25 seconds or more of finite mono audio, at most 2 million samples.")
    if np.max(np.abs(y)) > 1.0001:
        raise MeasurementError("Normalize audio amplitudes to [-1, 1] before analysis.")
    _check_fork_notice(s, y, rate)
    if np.std(y) < 1e-7:
        raise MeasurementError("No usable signal: the recording is silent or constant.")
    # Analyze at most ten seconds from the strongest half-second neighborhood, preserving source indices.
    duration = len(y) / rate
    window = min(len(y), int(rate * 10))
    blocks = max(1, len(y) // max(1, int(rate * .5)))
    energy = [np.mean(part ** 2) for part in np.array_split(y, blocks)]
    anchor = int((np.argmax(energy) + .5) * len(y) / blocks)
    start = min(max(0, anchor - window // 2), len(y) - window)
    source = y[start:start + window]
    segment = source - np.mean(source)
    # Downsample with an anti-aliasing filter only if it preserves the entire requested band.
    decimation = max(1, int(rate // max(8000, s.max_frequency_hz * 3)))
    effective_rate = rate
    if decimation > 1:
        segment = signal.resample_poly(segment, 1, decimation)
        effective_rate /= decimation
    frequency, freqs, power = _estimate(segment, effective_rate, s.min_frequency_hz, s.max_frequency_hz)
    resolution = effective_rate / len(segment)
    times = np.arange(len(segment)) / effective_rate
    basis = np.column_stack((np.cos(2 * np.pi * frequency * times),
                             np.sin(2 * np.pi * frequency * times), np.ones(len(times))))
    coefficients = np.linalg.lstsq(basis, segment, rcond=None)[0]
    model_residual = segment - basis @ coefficients
    explained = float(1 - np.sum(model_residual ** 2) / np.sum(segment ** 2))
    windows = _comparison_windows(source, rate, start, segment, effective_rate,
                                  s.min_frequency_hz, s.max_frequency_hz)
    estimates = [w["frequency_hz"] for w in windows if w["frequency_hz"] is not None]
    spread = float(np.std(estimates, ddof=1)) if len(estimates) >= 2 else None
    complete = spread is not None and len(estimates) == len(windows)
    # Without a measured scatter, disclose only the resolution and clock floor.
    scatter = (1.96 * spread) ** 2 if spread is not None else 0.
    half_width = float(np.sqrt(resolution ** 2 + scatter + (1.96 * frequency * clock) ** 2))
    valid = (freqs >= s.min_frequency_hz) & (freqs <= s.max_frequency_hz)
    band_power = power[valid]
    snr = float(np.max(band_power) / max(np.median(band_power), np.finfo(float).tiny))
    peaks, _ = signal.find_peaks(power)
    competing = [int(i) for i in peaks if s.min_frequency_hz <= freqs[i] <= s.max_frequency_hz
                 and abs(freqs[i] - frequency) > 1.5 * resolution
                 and power[i] > np.max(band_power) * .25]
    warnings = list(s.source_limitations)
    reliable = complete
    if not windows:
        warnings.append("No two disjoint windows span enough time and frequency bins. "
                        "Use a longer recording or widen the search band to check repeatability.")
    elif not complete:
        warnings.append(f"Only {len(estimates)} of {len(windows)} comparison windows produced a fit. "
                        "Inspect the window failures before using this estimate.")
    clipped = float(np.mean(np.abs(y) >= .999))
    if clipped > .001:
        warnings.append("Audio clipping is present; lower input gain and repeat the recording.")
        reliable = False
    if snr < 25:
        warnings.append("The spectral peak is weak relative to the noise floor.")
        reliable = False
    if explained < .7:
        warnings.append("A stationary sinusoid explains less than 70% of the analyzed signal energy. "
                        "Inspect multiple tones, transients or background noise before using this estimate.")
        reliable = False
    if competing:
        warnings.append("Other strong peaks are present. The reported component may be a harmonic or another source.")
        reliable = False
    if spread is not None and spread > max(2 * resolution, frequency * .001):
        warnings.append("Frequency changes across windows; the stationary sinusoid model is unreliable.")
        reliable = False
    if clock == 0:
        warnings.append("Sample-clock uncertainty is zero; frequency scaling assumes an exact clock.")
    interval_basis = "Resolution + window scatter + declared clock" if spread is not None else (
        "Resolution + declared clock only, repeatability unavailable")
    warnings.append("This envelope has no validated 95% coverage on arbitrary recordings. "
                    "Within-clip scatter cannot establish repeatability across independent recordings.")
    relative = half_width / frequency
    if relative > s.target_relative_uncertainty:
        warnings.append("The requested relative uncertainty has not been reached.")
    # Retain the strongest samples per spectrum bucket, not an aliasing-prone stride.
    ids = np.where(valid)[0]
    if len(ids) > 1600:
        ids = np.array([chunk[np.argmax(power[chunk])] for chunk in np.array_split(ids, 1600)])
    return {"domain": "acoustic", "status": "reliable" if reliable else "unreliable",
            "reference": reference_comparison(s, frequency),
            "source_kind": s.source_kind, "source_name": s.source_name,
            "quantity": {"name": "Dominant in-band frequency", "value": frequency, "unit": "Hz",
                         "interval_95": [frequency - half_width, frequency + half_width],
                         "interval_label": interval_basis + " (not validated 95% coverage)",
                         "relative_uncertainty": relative,
                         "target_reached": reliable and relative <= s.target_relative_uncertainty},
            "fit": {"x": [w["index"] for w in windows if w["frequency_hz"] is not None],
                    "observed": estimates,
                    "predicted": [frequency] * len(estimates), "residuals": [v - frequency for v in estimates],
                    "x_label": "Non-overlapping window", "y_label": "Frequency / Hz"},
            "spectrum": {"frequency_hz": freqs[ids].tolist(), "power": power[ids].tolist(),
                         "unit": "relative amplitude squared per Hz", "window": "Hann"},
            "waveform": _waveform(y, rate),
            "calibration": asdict(s.calibration), "warnings": warnings,
            "assumptions": compile_experiment(s)["assumptions"],
            "next_experiment": {"title": "Record an independent sample", "reason":
                "A separate recording tests repeatability. This fit uses at most ten seconds. "
                "Time alone cannot remove shared clock error or identify a fundamental.",
                "feasible": True, "status": "proposed",
                "settings": {"duration_seconds": min(s.budget_seconds, 10, max(2, duration * 2)),
                             "sample_rate_hz": rate, "mode": "proposed; not recorded"}, "candidates": []},
            "model_comparison": [{"model": "dominant stationary component", "window_estimates_hz": estimates,
                                  "sinusoid_explained_energy_fraction": explained,
                                  "window_sd_hz": spread, "comparison_windows": windows,
                                  "window_checks_complete": complete, "competing_peaks_hz": freqs[competing].tolist(),
                                  "peak_to_median_power": snr}],
            "provenance": {"observation_sha256": digest(y.tolist()), "specification_sha256": digest(s.to_dict()),
                           "calibration_basis": s.calibration_basis,
                           "source_attribution": s.source_attribution,
                           "samples": len(y), "sample_rate_hz": rate, "duration_seconds": duration,
                           "analysis_sample_range": [start, start + window], "fft_resolution_hz": resolution,
                           "analysis_sample_rate_hz": effective_rate, "decimation": decimation,
                           "validation": "No independently calibrated physical reference supplied"},
            "uncertainty_method": "Quadrature of one FFT bin and 1.96 × declared clock SD in Hz"
            + (" plus 1.96 × within-clip window SD" if spread is not None else ", window SD unavailable")
            + ". Coverage is unvalidated."}
