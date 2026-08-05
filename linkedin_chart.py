#!/usr/bin/env python
"""Presentation chart for the LinkedIn post.

Separate from plots.py on purpose: plots.py renders the analysis figures (boxplots,
full distributions, light surface). This renders ONE figure sized and typed for a
social feed, where the reader is on a phone, scrolling, and will not zoom.

Design decisions that follow from that reader:
  - 1200x1200 square. LinkedIn shows it uncropped on both mobile and desktop, and
    square buys more vertical room than 1200x627 for a 5-row chart.
  - The title states the finding. A feed reader should not have to derive it.
  - Every bar is directly labelled. There is an x-axis, but nobody reads an axis
    on a phone; the labels are what actually communicate.
  - Two themes, LIGHT by default. See the THEMES block for why the surface choice
    is forced by the brand palette rather than chosen for looks.

Usage:  python linkedin_chart.py [light] [dark]
Output: data/plots/linkedin_ratio.png, data/plots/linkedin_ratio_dark.png
"""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patheffects as pe
from matplotlib.patches import Patch

HERE = Path(__file__).parent
STATS = HERE / "data" / "stats.json"
OUT_TMPL = "data/plots/linkedin_ratio{suffix}.png"

# --- themes -------------------------------------------------------------------
# Brand accents: #575757 / #83A9C5 / #CEDAE8, all low-chroma and two of the same
# hue. The surface choice decides which of them can carry data:
#
#   LIGHT  #575757 works as a SERIES colour (7:1 on white), so the two bars pair
#          as gray/blue and separate at dE 26.7 normal / 26.0 colour-blind.
#          #CEDAE8 (1.38:1) cannot be a bar, so it becomes the gridline.
#   DARK   #575757 is too dark to be a bar, so the two blues must both be series,
#          and separation halves to dE 17.0 normal / 15.7 colour-blind.
#
# Light is therefore the stronger encoding, not just the cleaner look.
THEMES = {
    "light": dict(
        SURFACE="#ffffff",
        INK="#141414",       # headline, category labels, value labels
        INK_2="#4a4a4a",     # subheads
        INK_SUB="#6f6f6f",   # subtitle / body
        INK_3="#8a8a8a",     # axis ticks, footer, parity rule
        GRID="#CEDAE8",      # brand pale blue, recessive rule
        BILLED="#575757",    # tokens billed: the heavy, dominant bar
        PROSE="#83A9C5",     # response text
        HEADLINE_2="#141414",
    ),
    "dark": dict(
        SURFACE="#1a1a19",
        INK="#ffffff",
        INK_2="#d6d6d6",
        INK_SUB="#a8a8a8",
        INK_3="#8f8f8f",
        GRID="#575757",
        BILLED="#83A9C5",
        PROSE="#CEDAE8",
        HEADLINE_2="#CEDAE8",
    ),
}

CATEGORIES = ["factual", "code", "explain", "recommend", "condense"]


def load_ratios():
    s = json.loads(STATS.read_text())
    r = s["ratios"]["by_metric"]
    rows = [
        (c, r["output_tokens"][c]["ratio"], r["text_tokens"][c]["ratio"])
        for c in CATEGORIES
    ]
    rows.sort(key=lambda x: -x[1])          # biggest billed multiple at the top
    overall = (r["output_tokens"]["ALL"]["ratio"], r["text_tokens"]["ALL"]["ratio"])
    n = s["run"]["n_records"]
    return rows, overall, n


def fit_text(fig, x, y, s, *, size, color, weight="bold", right=0.955, floor=9.0):
    """Place text, shrinking it until its right edge sits inside `right`.

    The copy on this chart changes often. Without this, a longer headline just
    runs off the canvas and renders a broken image with no error.
    """
    txt = fig.text(x, y, s, fontsize=size, color=color, va="top", fontweight=weight)
    renderer = fig.canvas.get_renderer()
    while size > floor:
        if txt.get_window_extent(renderer).x1 / fig.bbox.width <= right:
            break
        size -= 0.5
        txt.set_fontsize(size)
    return txt


def render(theme: str = "light"):
    T = THEMES[theme]
    SURFACE, INK, INK_2, INK_3 = T["SURFACE"], T["INK"], T["INK_2"], T["INK_3"]
    GRID, BILLED, PROSE, HEADLINE_2 = T["GRID"], T["BILLED"], T["PROSE"], T["HEADLINE_2"]
    INK_SUB = T["INK_SUB"]
    rows, (all_billed, all_prose), n = load_ratios()

    fig = plt.figure(figsize=(12, 12), dpi=100)
    fig.patch.set_facecolor(SURFACE)
    ax = fig.add_axes([0.175, 0.132, 0.775, 0.560])
    ax.set_facecolor(SURFACE)
    fig.canvas.draw()

    h = 0.34
    gap = 0.045                              # surface gap between paired bars

    for i, (cat, billed, prose) in enumerate(rows):
        # y is inverted below, so the SMALLER offset renders on top: billed first,
        # matching the reference layout.
        yb = i - (h + gap) / 2
        yp = i + (h + gap) / 2
        ax.barh(yb, billed, height=h, color=BILLED, zorder=3)
        ax.barh(yp, prose, height=h, color=PROSE, zorder=3)
        for yy, v in ((yb, billed), (yp, prose)):
            ax.annotate(f"{v:.2f}\u00d7", xy=(v, yy), xytext=(9, 0),
                        textcoords="offset points", va="center", ha="left",
                        fontsize=15.5, color=INK, zorder=5,
                        path_effects=[pe.withStroke(linewidth=3, foreground=SURFACE)])

    # Parity marker: 1.0x is "same as Opus 4.8", the only reference point that matters.
    ax.axvline(1.0, color=INK_3, linestyle=(0, (5, 4)), linewidth=1.6, zorder=4)

    ax.set_yticks(list(range(len(rows))))
    ax.set_yticklabels([c for c, _, _ in rows], fontsize=19, color=INK)
    ax.invert_yaxis()

    top = max(b for _, b, _ in rows)
    ax.set_xlim(0, top * 1.17)
    ticks = [0, 0.5, 1.0, 1.5, 2.0, 2.5, 3.0]
    ax.set_xticks(ticks)
    ax.set_xticklabels([f"{v:.1f}\u00d7" for v in ticks], fontsize=14, color=INK_3)
    ax.xaxis.grid(True, color=GRID, linewidth=1.0, zorder=0)
    ax.set_axisbelow(True)
    for sp in ax.spines.values():
        sp.set_visible(False)
    ax.tick_params(length=0, pad=10)

    # --- the inversion, called out in the empty space beside the top pair -----
    top_cat, top_billed, top_prose = rows[0]
    # Offset clears the bar's own value label; "near-lowest" because condense is
    # actually the lowest prose ratio, so "lowest" would be wrong.
    ax.annotate("widest cost gap,\nnear-lowest text growth",
                xy=(top_prose + 0.38, (h + gap) / 2), va="center", ha="left",
                fontsize=14, color=INK_2, zorder=6, linespacing=1.45,
                path_effects=[pe.withStroke(linewidth=3, foreground=SURFACE)])

    # --- title block ---------------------------------------------------------
    # Laid out from a list and auto-fitted rather than hand-positioned: the copy
    # gets edited often, and a headline that silently runs off the canvas is the
    # failure mode. fit_text shrinks a line until it sits inside the margin.
    # The hook leads; the two answer lines sit a clear step below it in size,
    # colour and prominence. Equal weight across all three read as a wall of text
    # and buried the question the post is actually asking.
    TITLE = [
        ("Is Opus getting chattier?", INK, 30, "bold"),
        ("Opus 5 billed 2.4\u00d7 the tokens of Opus 4.8. Response text only grew 1.5\u00d7.", INK_2, 20, "bold")
    ]
    y = 0.958
    for line, colour, size, weight in TITLE:
        fit_text(fig, 0.055, y, line, size=size, color=colour, weight=weight)
        y -= size * 0.00172 + 0.0015          # step scales with the line's size

    fig.text(0.055, y - 0.008,
             "Median response per task type relative to Opus 4.8. The gap between each\n"
             "pair of bars is thinking tokens. Dashed line marks parity with Opus 4.8.",
             fontsize=15.5, color=INK_SUB, va="top", linespacing=1.6)

    # --- legend, sitting directly above the plot -----------------------------
    ax.legend(handles=[Patch(facecolor=BILLED, label="Tokens billed (incl. thinking)"),
                       Patch(facecolor=PROSE, label="Response text")],
              loc="lower left", bbox_to_anchor=(0.0, 1.02), ncol=2, frameon=False,
              fontsize=16, labelcolor=INK, handlelength=1.1, handleheight=1.1,
              columnspacing=1.8, borderpad=0, handletextpad=0.6)

    # --- footer --------------------------------------------------------------
    fit_text(fig, 0.055, 0.068,
             f"Medians from {n} responses \u00b7 25 prompts \u00d7 2 models \u00d7 5 runs "
             "\u00b7 identical params (adaptive thinking, effort=high, no system prompt)",
             size=12.5, color=INK_3, weight="normal")

    out = HERE / OUT_TMPL.format(suffix="" if theme == "light" else f"_{theme}")
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, facecolor=SURFACE)
    plt.close(fig)
    print(f"Wrote {out}  [{theme}]")


if __name__ == "__main__":
    import sys
    for th in (sys.argv[1:] or ["light"]):
        render(th)
