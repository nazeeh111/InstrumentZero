"""Render two views of the same drift detection counts in the persistence study."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

os.environ.setdefault("MPL_IGNORE_SYSTEM_FONTS", "1")
os.environ.setdefault("MPLBACKEND", "Agg")

import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
from plot_diagnosis import BASE, BG, GRID, INK, MUTED, SPRING

STUDY = Path(__file__).resolve().parents[1] / "benchmarks/spring-v1/relaxation/results.json"
POLICIES = (
    ("bracket", "Original"),
    ("order_only", "Order only"),
    ("fit_only", "Fit only"),
    ("decay", "Combined"),
)


def plot(out, mobile):
    data = json.loads(STUDY.read_bytes())["groups"]["persistent"]
    width, height = (640, 1040) if mobile else (1440, 600)
    fig = plt.figure(figsize=(width / 100, height / 100), dpi=100, facecolor=BG)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set(xlim=(0, width), ylim=(height, 0))
    ax.set_axis_off()

    def text(x, y, value, size, color=INK, bold=False, mono=False, align="left"):
        ax.text(
            x,
            y,
            value,
            ha=align,
            va="center",
            fontsize=size * 0.72,
            color=color,
            weight="bold" if bold else "normal",
            family="DejaVu Sans Mono" if mono else "DejaVu Sans",
        )

    pad = 38 if mobile else 50
    text(pad, 44, "SIMULATION   /   12 s LOAD MEMORY", 20, SPRING, True, True)
    if not mobile:
        text(width - pad, 44, "160 SETUPS    ·    640 CASES", 20, MUTED, mono=True, align="right")
    text(
        pad,
        100,
        "Can the sensor distinguish drift from earlier loads?"
        if not mobile
        else "Did the policy detect drift?",
        35 if mobile else 39,
        bold=True,
    )
    panels = [
        ("drift_fp", "FALSE ALARMS", "No drift was present", "Fewer calls are better", "n_drift_off", BASE),
        ("drift_tp", "TRUE DETECTIONS", "Drift was present", "More calls are better", "n_drift_on", SPRING),
    ]
    panel_w = width - 2 * pad if mobile else (width - 3 * pad) / 2
    for j, (field, title, subtitle, note, total_key, color) in enumerate(panels):
        x = pad if mobile else pad + j * (panel_w + pad)
        top = 181 + j * 422 if mobile else 184
        text(x, top, title, 19, color, True, True)
        text(x, top + 41, subtitle, 29, bold=True)
        text(x, top + 79, note, 22, MUTED)
        bar_x = x + 157
        bar_w = panel_w - 229
        for index, (key, label) in enumerate(POLICIES):
            y = top + 140 + index * 55
            count, denom = data[key][field], data[key][total_key]
            assert denom == 320 and 0 <= count <= denom
            text(x, y, label, 23, bold=index in (0, 3))
            ax.add_patch(Rectangle((bar_x, y - 10), bar_w, 20, facecolor=GRID))
            ax.add_patch(Rectangle((bar_x, y - 10), bar_w * count / denom, 20, facecolor=color))
            text(x + panel_w, y, str(count), 25, color, True, True, "right")
        for frac in (0, 0.5, 1):
            at = bar_x + bar_w * frac
            ax.plot([at, at], [top + 331, top + 339], lw=1, color=MUTED)
            text(at, top + 362, str(int(320 * frac)), 18, MUTED, False, True, "center")
        ax.plot([bar_x, bar_x + bar_w], [top + 331] * 2, lw=1, color=GRID)
    if mobile:
        ax.plot([pad, width - pad], [568, 568], lw=1.5, color=GRID)
    else:
        ax.plot([width / 2, width / 2], [166, 555], lw=1.5, color=GRID)
    name = "memory-mobile" if mobile else "memory"
    fig.savefig(out / (name + ".png"), dpi=100)
    plt.close(fig)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--output", required=True, type=Path)
    args = ap.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    for small in (False, True):
        plot(args.output, small)
