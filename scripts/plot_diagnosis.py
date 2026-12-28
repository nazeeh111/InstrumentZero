"""Render an exact, noise-free illustration from the two observational twins."""

from __future__ import annotations

import argparse
import os
from pathlib import Path

# Only the distributed DejaVu fonts are used. Avoid host font discovery.
os.environ.setdefault("MPL_IGNORE_SYSTEM_FONTS", "1")
os.environ.setdefault("MPLBACKEND", "Agg")

import matplotlib as mpl
import matplotlib.pyplot as plt
from matplotlib.patches import Circle, FancyBboxPatch, Rectangle

from instrumentzero.arena.simulator import make_case

BG, INK, MUTED = "#10282B", "#F4F4E9", "#B3CAC7"
SPRING, BASE, GRID = "#69E3CB", "#FFC374", "#345052"
mpl.rcParams.update(
    {"svg.hashsalt": "compliance-twins", "svg.fonttype": "path", "font.family": "DejaVu Sans"}
)


def generate(output, small=False):
    left, right = (make_case(42, condition="unresolved", twin=i) for i in (0, 1))
    width, height = (640, 1040) if small else (1460, 542)
    fig = plt.figure(figsize=(width / 100, height / 100), dpi=100, facecolor=BG)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set(xlim=(0, width), ylim=(height, 0))
    ax.set_axis_off()

    def text(x, y, s, size=20, color=INK, weight="normal", align="left", mono=False):
        ax.text(
            x,
            y,
            s,
            ha=align,
            va="center",
            fontsize=size * 0.72,
            color=color,
            weight=weight,
            family="DejaVu Sans Mono" if mono else "DejaVu Sans",
        )

    def line(x1, y1, x2, y2, color=GRID, lw=1.5):
        ax.plot([x1, x2], [y1, y2], color=color, lw=lw, solid_capstyle="round")

    def panel(x, y, title, caption):
        text(x, y, title, 18, SPRING, "bold", mono=True)
        text(x, y + 49, caption, 31, weight="bold")

    x0 = 42 if small else 56
    panel(x0, 45, "01   OPTICAL SENSOR", "One curve fits both setups")
    x, y = x0 + 49, 369
    w = 488 if small else 480
    text(x0, 155, "Travel (mm)", 20, MUTED)
    for v in (0, 3, 6, 9, 12):
        yy = y - v * 14.5
        line(x, yy, x + w, yy)
        text(x - 19, yy, str(v), 18, MUTED, align="right", mono=True)
    for i in range(5):
        xx = x + w * i / 4
        line(xx, y, xx, y - 174)
        text(xx, y + 30, f"{i / 5:.1f}", 18, MUTED, align="center", mono=True)
    for i in range(4):
        line(x + i * w / 4, y - i * 43.5, x + (i + 1) * w / 4, y - (i + 1) * 43.5, INK, 2.5)
    for f in [0.0, 0.2, 0.4, 0.8]:
        totals = [(case.compliance + case.mount) * f for case in (left, right)]
        assert totals[0] == totals[1] == 15 * f
        xx, yy = x + w * f / 0.8, y - 14.5 * totals[0]
        ax.add_patch(Circle((xx, yy), 9, facecolor=INK, edgecolor=BG, lw=2, zorder=4))
    text(x + w / 2, y + 76, "Applied force (N)", 20, MUTED, align="center")
    if small:
        line(42, 490, 598, 490)
        x1, y1 = 42, 545
    else:
        line(670, 48, 670, 477)
        x1, y1 = 728, 45
    panel(x1, y1, "02   INDEPENDENT GAUGE", "A base gauge separates them")
    w = 550 if small else 652
    for j, (name, case) in enumerate([("Softer spring", left), ("More flexible mount", right)]):
        yy = y1 + 128 + 139 * j
        travel = case.response(0.8)
        motion = 0.8 * case.mount
        assert abs(travel + motion - 12) < 1e-12
        text(x1, yy, name, 23, weight="bold")
        text(x1 + w, yy, "12.0 mm", 21, MUTED, align="right", mono=True)
        xx = x1 + w * travel / 12
        for xstart, xend, col in ((x1, xx, SPRING), (xx, x1 + w, BASE)):
            ax.add_patch(
                FancyBboxPatch(
                    (xstart, yy + 24),
                    xend - xstart - 4,
                    27,
                    boxstyle="round,pad=0,rounding_size=3",
                    facecolor=col,
                    linewidth=0,
                )
            )
        text(x1, yy + 76, f"{travel:.1f} mm spring", 21, SPRING, mono=True)
        text(x1 + w, yy + 76, f"{motion:.1f} mm base", 21, BASE, align="right", mono=True)
    text(x1, y1 + 409, "At 0.8 N, base travel differs by 1.2 mm.", 22, MUTED)
    ax.add_patch(Rectangle((0, height - 41), width, 41, facecolor="#0B2022", linewidth=0))
    text(x0, height - 20, "IDEAL SIMULATION     /     ZERO READOUT NOISE", 15, MUTED, mono=True)
    if not small:
        text(width - 56, height - 20, "TRAVEL = SPRING + BASE", 15, MUTED, align="right", mono=True)
    stem = "twins-mobile" if small else "twins"
    fig.savefig(
        output / (stem + ".svg"),
        metadata={"Date": None, "Title": "Equal optical travel with two different supports"},
    )
    fig.savefig(output / (stem + ".png"), dpi=100)
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    for mobile in (False, True):
        generate(args.output, mobile)
