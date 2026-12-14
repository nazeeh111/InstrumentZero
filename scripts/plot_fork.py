"""Render the Lab's recorded acoustic example from its verified PCM input."""
import argparse
import os
from pathlib import Path

import numpy as np

from instrumentzero.examples import acoustic_example

ROOT = Path(__file__).resolve().parents[1]
INK, QUIET, BLUE, OCHRE = "#222923", "#505b51", "#375cbd", "#9c391e"
PAPER, WASH = "#fdfcf8", "#f9e5d9"


def draw(result, mobile):
    # Only the bundled DejaVu faces are needed for the portable figures.
    os.environ.setdefault("MPL_IGNORE_SYSTEM_FONTS", "1")
    from matplotlib.figure import Figure

    source, wave = result["provenance"], result["waveform"]
    rate, count = source["sample_rate_hz"], source["samples"]
    start, stop = np.array(source["analysis_sample_range"]) / rate
    bins = np.arange(0, count, wave["samples_per_bucket"])
    centers = (bins + np.r_[bins[1:], count]) / (2 * rate)
    pairs = np.array(wave["amplitude"]).reshape(-1, 2)
    estimates = result["model_comparison"][0]["window_estimates_hz"]
    if len(estimates) != 4 or wave["representation"] != "min_max_pairs":
        raise ValueError("Review the changed comparison or waveform before rendering the example.")

    fig = Figure(figsize=(5.2, 7.2) if mobile else (10, 5.4), facecolor=PAPER)
    x = .065 if mobile else .048

    def text(left, top, label, size=12, color=INK, family="DejaVu Sans", **kwargs):
        fig.text(left, 1 - top, label, fontsize=size, color=color, family=family, va="top", **kwargs)

    text(x, .045, "INSTRUMENTZERO    /    RECORDED AUDIO", 11, OCHRE, weight="bold")
    text(x, .098 if mobile else .112, "Tuning fork", 25, INK, "DejaVu Serif")
    text(x, .161 if mobile else .202, f"Nominal label 440 Hz  ·  {rate / 1000:g} kHz mono", 12, QUIET)
    right = {"ha": "right"} if not mobile else {}
    value_x = x if mobile else 1 - x
    text(value_x, .219 if mobile else .092, f'{result["quantity"]["value"]:.3f} Hz', 27,
         BLUE, "DejaVu Sans Mono", **right)
    text(value_x, .285 if mobile else .202, "Dominant frequency in the shaded interval", 11, QUIET, **right)

    ax = fig.add_axes([.145, .44, .777, .18] if mobile else [.108, .44, .818, .248])
    ax.set_facecolor(PAPER)
    ax.axvspan(start, stop, color=WASH, linewidth=0)
    ax.vlines(centers, pairs.min(axis=1), pairs.max(axis=1), color=BLUE, linewidth=.95)
    ax.axhline(0, color=INK, linewidth=.4)
    ax.axvline(stop, color=OCHRE, linewidth=1.1)
    ax.set(xlim=(0, count / rate), ylim=(-.85, .85), yticks=[-.8, 0, .8])
    ticks = [0, 10, 20] if mobile else [0, 5, 10, 15, 20, 25]
    ax.set_xticks([*ticks, count / rate], [*(f"{n} s" for n in ticks), f"{count/rate:.2f} s"])
    ax.tick_params(length=0, pad=8, labelsize=10, colors=QUIET)
    ax.spines[:].set_visible(False)
    text(x, .345 if mobile else .266, f"Relative amplitude    /    {len(bins)} min–max pairs", 11, QUIET)

    text(x, .642 if mobile else .686, "FOUR DISJOINT FITS", 11, OCHRE, weight="bold")
    edges = np.linspace(start, stop, 5)
    for i, estimate in enumerate(estimates):
        row, col = divmod(i, 2 if mobile else 4)
        left = x + col * (.46 if mobile else .235)
        top = (.69 if mobile else .746) + row * .103
        text(left, top, f"{edges[i]:g}–{edges[i+1]:g} s", 11, QUIET)
        text(left, top + (.036 if mobile else .049), f"{estimate:.3f} Hz", 14, INK, "DejaVu Sans Mono")
    text(x, .917, "CC0  ·  jmuehlhans    /    Clock calibration unverified", 10 if mobile else 11, QUIET)
    return fig


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="Fresh directory for both figure sizes")
    args = parser.parse_args()
    result = acoustic_example(ROOT / "data")["result"]
    args.output.mkdir(parents=True, exist_ok=False)
    for mobile, name in ((False, "fork.png"), (True, "fork-mobile.png")):
        draw(result, mobile).savefig(args.output / name, dpi=150)


if __name__ == "__main__":
    main()
