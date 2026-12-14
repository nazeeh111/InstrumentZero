"""Recorded fork identity, disjoint comparison support and native waveform extrema."""
import io
import json
import subprocess
import sys
import zipfile
from pathlib import Path

import numpy as np
import pytest
from scipy.io import wavfile

from instrumentzero.acoustic import _waveform, analyze_audio, load_wav
from instrumentzero.cli import main
from instrumentzero.examples import FORK_PCM_SHA256, acoustic_example, tuning_fork_samples
from instrumentzero.export import export_package
from instrumentzero.spec import MeasurementError

DATA = Path(__file__).parents[1] / "data"
FORK = DATA / "tuning-fork-440Hz.wav"
SPEC = {"domain": "acoustic", "source_kind": "synthetic", "question": "What is the dominant frequency?",
        "min_frequency_hz": 100, "max_frequency_hz": 1000, "target_relative_uncertainty": .03,
        "calibration": {"sample_clock_relative_sd": .0001}}


def tone(seconds):
    return .2 * np.sin(2 * np.pi * 440 * np.arange(round(8000 * seconds)) / 8000)


def test_fork_matches_recording_receipt_and_all_native_extrema():
    receipt = next(d for d in json.loads((DATA / "provenance.json").read_text())["datasets"]
                   if d["id"] == "tuning-fork-440Hz")
    assert receipt["pcm_sha256"] == FORK_PCM_SHA256
    bundle = acoustic_example(DATA, include_samples=True)
    y, rate = load_wav(FORK)
    assert bundle["sample_rate_hz"] == rate == receipt["sample_rate_hz"]
    np.testing.assert_array_equal(bundle["samples"], y)
    result = bundle["result"]
    assert result["quantity"]["value"] == pytest.approx(440.208162, abs=1e-4)
    assert result["model_comparison"][0]["window_sd_hz"] == pytest.approx(.020371, abs=1e-4)
    assert FORK_PCM_SHA256 in result["provenance"]["source_attribution"][0]["modifications"]
    check_extrema(result["waveform"], y, rate)
    narrow = dict(bundle["spec"], min_frequency_hz=439.8, max_frequency_hz=440.7)
    fitted = analyze_audio(narrow, y, rate)
    assert fitted["quantity"]["value"] == pytest.approx(result["quantity"]["value"], abs=1e-5)
    assert len(fitted["model_comparison"][0]["window_estimates_hz"]) == 2


def test_wrong_recording_name_samples_or_clock_never_receive_the_demo_attribution(tmp_path, capsys):
    wavfile.write(tmp_path / "other-440-test.wav", 8000, tone(2))
    output = tmp_path / "substitute.zip"
    command = ["demo", "acoustic", "--data-dir", str(tmp_path), "--export", str(output)]
    assert main(command) == 2 and not output.exists()
    assert "Restore" in capsys.readouterr().err
    rate, pcm = wavfile.read(FORK)
    source = tmp_path / FORK.name
    # A different valid WAV header around the correct PCM stays admissible.
    wavfile.write(source, rate, pcm)
    _, verified = tuning_fork_samples(tmp_path)
    assert verified == rate
    wavfile.write(source, rate // 2, pcm)
    assert main(command) == 2 and not output.exists()
    assert "rate" in capsys.readouterr().err
    pcm[123] ^= 1
    wavfile.write(source, rate, pcm)
    assert main(command) == 2 and not output.exists()
    assert "PCM differs" in capsys.readouterr().err


@pytest.mark.parametrize("seconds,count", [(.25, 0), (.49, 0), (.5, 2), (.75, 2), (1, 4), (2, 4)])
def test_comparison_count_is_measured_and_sd_is_never_imputed(seconds, count):
    result = analyze_audio(SPEC, tone(seconds), 8000)
    model, = result["model_comparison"]
    assert len(model["window_estimates_hz"]) == len(model["comparison_windows"]) == count
    assert model["window_checks_complete"] is bool(count)
    if count:
        assert model["window_sd_hz"] == pytest.approx(np.std(model["window_estimates_hz"], ddof=1))
    else:
        assert model["window_sd_hz"] is None
        assert result["status"] == "unreliable" and not result["quantity"]["target_reached"]
        assert "unavailable" in result["quantity"]["interval_label"]


def test_silent_middle_window_cannot_disappear_from_the_record():
    y = tone(2)
    y[4000:8000] = 0
    result = analyze_audio(SPEC, y, 8000)
    model, = result["model_comparison"]
    assert result["status"] == "unreliable"
    assert not model["window_checks_complete"]
    assert result["fit"]["x"] == [0, 2, 3]
    failed = model["comparison_windows"][1]
    assert failed["frequency_hz"] is None and "silent" in failed["reason"]


def check_extrema(wave, y, rate):
    indices = np.rint(np.array(wave["time_s"]) * rate).astype(int)
    assert len(indices) <= 1600 and np.all(np.diff(indices) >= 0)
    assert wave["peak_sample"] == np.argmax(np.abs(y))
    np.testing.assert_array_equal(wave["amplitude"], y[indices])
    step = wave["samples_per_bucket"]
    if step == 1:
        np.testing.assert_array_equal(y, wave["amplitude"])
        return
    pairs = np.asarray(wave["amplitude"]).reshape(-1, 2)
    starts = np.arange(0, len(y), step)
    np.testing.assert_array_equal(pairs.min(axis=1), np.minimum.reduceat(y, starts))
    np.testing.assert_array_equal(pairs.max(axis=1), np.maximum.reduceat(y, starts))
    np.testing.assert_array_equal(indices // step, starts.repeat(2) // step)


@pytest.mark.parametrize("length", [1599, 1600, 1601, 3201, 16000])
def test_preview_keeps_one_sample_impulses_negative_values_and_the_last_partial_bin(length):
    y = np.zeros(length)
    y[49], y[min(length - 2, 4923)], y[-1] = -.63, .81, -.35
    check_extrema(_waveform(y, 8000), y, 8000)


def test_export_replay_declines_a_changed_clock(tmp_path):
    package = export_package({"spec": SPEC, "samples": tone(1), "sample_rate_hz": 8000})
    with zipfile.ZipFile(io.BytesIO(package)) as archive:
        archive.extractall(tmp_path)
    path = tmp_path / "observations.json"
    observations = json.loads(path.read_text())
    observations["sample_rate_hz"] = 8100
    path.write_text(json.dumps(observations))
    result = subprocess.run([sys.executable, "reproduce.py"], cwd=tmp_path, capture_output=True, text=True)
    assert result.returncode != 0 and "sample_rate_hz" in result.stderr
    assert not (tmp_path / "reproduced-result.json").exists()


def test_single_wav_read_and_pcm_scaling(tmp_path, monkeypatch):
    stereo = np.array([[0, 255], [128, 128], [255, 255]], dtype=np.uint8)
    calls = []

    def read(path):
        calls.append(path)
        return 8000, stereo

    monkeypatch.setattr(wavfile, "read", read)
    values, _ = load_wav(tmp_path / "stereo.wav")
    assert len(calls) == 1
    np.testing.assert_array_equal(values, [-.5 / 128, 0, 127 / 128])
    with pytest.raises(MeasurementError, match="Nyquist"):
        analyze_audio(SPEC, values, 1000)


def test_reopened_fork_spec_rechecks_the_actual_clock_and_exact_normalized_samples(tmp_path, capsys):
    bundle = acoustic_example(DATA, include_samples=True)
    spec = bundle["spec"]
    spec_path = tmp_path / "fork-spec.json"
    spec_path.write_text(json.dumps(spec))
    other = .35 * np.sin(2 * np.pi * 610 * np.arange(64000) / 16000)
    wav = tmp_path / "other.wav"
    wavfile.write(wav, 16000, other)
    output = tmp_path / "substitute.zip"
    assert main(["analyze", str(spec_path), str(wav), "--export", str(output)]) == 2
    refused = capsys.readouterr()
    assert not refused.out and "verified tuning fork" in refused.err and not output.exists()
    with pytest.raises(MeasurementError, match="verified tuning fork"):
        export_package({"spec": spec, "samples": other, "sample_rate_hz": 16000})
    raw = bundle["samples"]
    with pytest.raises(MeasurementError, match="verified tuning fork"):
        analyze_audio(spec, raw, 47999)
    for delta in (1/32768, 1e-12):
        changed = raw.copy()
        changed[123] += delta
        with pytest.raises(MeasurementError, match="verified tuning fork"):
            analyze_audio(spec, changed, 48000)
    # Equivalent PCM normalized into a float WAV is still the same evidence.
    wavfile.write(wav, 48000, raw)
    reopened = analyze_audio(spec, *load_wav(wav))
    assert reopened == bundle["result"]
    assert reopened["model_comparison"][0]["window_estimates_hz"] == pytest.approx(
        [440.18371700273394, 440.20613535031697, 440.22038825112406, 440.2307736216677],
        abs=1e-5, rel=0,
    )


def test_ordinary_recordings_keep_user_supplied_data_notices():
    notice = {"title": "Original 610 Hz tone", "source_url": "https://example.org/my-recording",
              "creators": ["Tone maker"], "license": "CC0-1.0",
              "license_url": "https://creativecommons.org/publicdomain/zero/1.0/",
              "modifications": "Verified duration. Normalized to peak 0.35."}
    samples = .35 * np.sin(2 * np.pi * 610 * np.arange(64000) / 16000)
    package = export_package({"spec": dict(SPEC, source_attribution=[notice]),
                              "samples": samples, "sample_rate_hz": 16000})
    with zipfile.ZipFile(io.BytesIO(package)) as archive:
        assert json.loads(archive.read("source-attribution.json")) == [notice]
        assert json.loads(archive.read("result.json"))["quantity"]["value"] == pytest.approx(610, abs=.0001)
        assert notice["modifications"] in archive.read("DATA-NOTICES.txt").decode()


@pytest.mark.parametrize("rate", [8000, 16000, 48000])
def test_no_filtered_neighbor_can_supply_a_missing_source_window(rate):
    y = .35 * np.sin(2 * np.pi * 284 * np.arange(2*rate) / rate)
    y[rate//2:rate] = 0
    result = analyze_audio(SPEC, y, rate)
    model, = result["model_comparison"]
    missing = model["comparison_windows"][1]
    assert missing["source_sample_range"] == [rate//2, rate]
    assert missing["analysis_sample_range"] == [4000, 8000]
    assert missing["frequency_hz"] is None and "silent" in missing["reason"]
    assert not model["window_checks_complete"] and result["fit"]["x"] == [0, 2, 3]
    assert result["status"] == "unreliable" and not result["quantity"]["target_reached"]


@pytest.mark.parametrize("rate", [8000, 16000, 48000])
@pytest.mark.parametrize("seconds,missing,count", [(.5, 1, 0), (.5, 0, 2), (1, 1, 2), (1, 0, 4)])
def test_source_frame_limits_apply_before_and_after_resampling(rate, seconds, missing, count):
    n = int(rate * seconds) - missing
    y = .35 * np.sin(2 * np.pi * 440 * np.arange(n) / rate)
    result = analyze_audio(SPEC, y, rate)
    model, = result["model_comparison"]
    windows = model["comparison_windows"]
    assert len(windows) == count and model["window_checks_complete"] is bool(count)
    assert (model["window_sd_hz"] is not None) is bool(count)
    assert result["quantity"]["target_reached"] is bool(count)
    source_stop = analysis_stop = 0
    for w in windows:
        a, b = w["source_sample_range"]
        c, d = w["analysis_sample_range"]
        assert a == source_stop and c == analysis_stop
        assert b - a >= rate // 4 and d - c >= 2000
        source_stop, analysis_stop = b, d
    if count:
        assert source_stop == n and analysis_stop == int(np.ceil(n / (rate // 8000)))
