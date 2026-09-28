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


# --- which panels to draw -----------------------------------------------------
# One panel per comparison, all denominated in the same baseline so the panels can
# be read across. Both use the effort=high Opus 5.5 arm, which keeps the footer's
# "identical params" claim true; the medium-effort arm is a callout line, not a
# bar, because mixing it in would put two different settings on one axis.
BASELINE_ARM = "claude-opus-4-8@high"
PANELS = [
    {"arm": "claude-opus-5@high",   "title": "Opus 5"},
    {"arm": "claude-opus-5-5@high", "title": "Opus 5.5"},
]
DEFAULT_EFFORT_ARM = "claude-opus-5-5@medium"

# One phrase per metric, used identically here, in the legend, and in the writeup.
BILLED_LABEL = "Tokens billed (incl. thinking)"
PROSE_LABEL = "Response text"


def _cid(other: str, baseline: str = BASELINE_ARM) -> str:
    return f"{other}__vs__{baseline}"


def load_ratios():
    """Per-panel ratio rows, in ONE shared row order.

    Row order is set by the first available panel's billed ratio and reused
    everywhere. Sorting each panel on its own numbers would put the same task type
    on different rows in each panel, which is the one thing that makes a pair of
    small multiples unreadable.
    """
    s = json.loads(STATS.read_text())
    r = s["ratios"]

    panels = []
    for spec in PANELS:
        block = r.get(_cid(spec["arm"]))
        if block is None:
            print(f"  note: no data yet for {spec['arm']}; skipping that panel")
            continue
        m = block["by_metric"]
        panels.append({
            **spec,
            "by_cat": {c: (m["output_tokens"][c]["ratio"], m["text_tokens"][c]["ratio"])
                       for c in CATEGORIES
                       if m["output_tokens"].get(c) and m["text_tokens"].get(c)},
            "overall": (m["output_tokens"]["ALL"]["ratio"], m["text_tokens"]["ALL"]["ratio"]),
        })
    if not panels:
        raise SystemExit("FATAL: stats.json holds no comparison this chart can draw.")

    order = sorted(panels[0]["by_cat"], key=lambda c: -panels[0]["by_cat"][c][0])
    for p in panels:
        p["rows"] = [(c, *p["by_cat"][c]) for c in order if c in p["by_cat"]]

    # The default-effort arm is a sentence, not a bar. None when not yet collected.
    de = r.get(_cid(DEFAULT_EFFORT_ARM))
    default_effort = None
    if de is not None:
        dm = de["by_metric"]
        default_effort = (dm["output_tokens"]["ALL"]["ratio"], dm["text_tokens"]["ALL"]["ratio"])

    return panels, default_effort, s["run"]["n_records"], len(s["run"]["arms"])


def _ticks(top: float) -> list[float]:
    """Half-unit ticks covering the data. The old fixed list stopped at 3.0 and
    would have silently clipped any ratio above it."""
    n = int(top // 0.5) + 1
    return [i * 0.5 for i in range(n + 1)]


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
    GRID, BILLED, PROSE = T["GRID"], T["PROSE"], T["PROSE"]
    BILLED, PROSE = T["BILLED"], T["PROSE"]
    INK_SUB = T["INK_SUB"]
    panels, default_effort, n, n_arms = load_ratios()

    fig = plt.figure(figsize=(12, 12), dpi=100)
    fig.patch.set_facecolor(SURFACE)
    fig.canvas.draw()

    h = 0.34
    gap = 0.045                              # surface gap between paired bars

    # Shared x limit across every panel. Panels drawn to different scales would
    # make a longer bar mean nothing, which defeats the whole point of faceting.
    top = max(b for p in panels for _, b, _ in p["rows"])
    xmax = top * 1.20
    ticks = _ticks(top)

    n_rows = max(len(p["rows"]) for p in panels)
    # left margin clears the longest y label ("recommend") at 17pt
    left, right_edge = 0.160, 0.965
    span = right_edge - left
    pad = 0.045
    pw = (span - pad * (len(panels) - 1)) / len(panels)

    axes = []
    for k, p in enumerate(panels):
        ax = fig.add_axes([left + k * (pw + pad), 0.150, pw, 0.505])
        axes.append(ax)
        ax.set_facecolor(SURFACE)

        for i, (cat, billed, prose) in enumerate(p["rows"]):
            # y is inverted below, so the SMALLER offset renders on top: billed
            # first, matching the reference layout.
            yb = i - (h + gap) / 2
            yp = i + (h + gap) / 2
            ax.barh(yb, billed, height=h, color=BILLED, zorder=3)
            ax.barh(yp, prose, height=h, color=PROSE, zorder=3)
            for yy, v in ((yb, billed), (yp, prose)):
                ax.annotate(f"{v:.2f}×", xy=(v, yy), xytext=(7, 0),
                            textcoords="offset points", va="center", ha="left",
                            fontsize=13, color=INK, zorder=5,
                            path_effects=[pe.withStroke(linewidth=3, foreground=SURFACE)])

        # Parity marker: 1.0x is "same as Opus 4.8", the only reference that matters.
        ax.axvline(1.0, color=INK_3, linestyle=(0, (5, 4)), linewidth=1.6, zorder=4)

        ax.set_yticks(list(range(n_rows)))
        # Category labels on the leftmost panel only: the panels share a row order,
        # so repeating them would be noise.
        ax.set_yticklabels([c for c, _, _ in p["rows"]] if k == 0 else [],
                           fontsize=17, color=INK)
        ax.set_ylim(n_rows - 0.5, -0.5)
        ax.set_xlim(0, xmax)
        ax.set_xticks(ticks)
        ax.set_xticklabels([f"{v:.1f}×" for v in ticks], fontsize=12, color=INK_3)
        ax.xaxis.grid(True, color=GRID, linewidth=1.0, zorder=0)
        ax.set_axisbelow(True)
        for sp in ax.spines.values():
            sp.set_visible(False)
        ax.tick_params(length=0, pad=8)

        # Panel title names the arm; "vs Opus 4.8" is said once, in the subtitle.
        ax.set_title(p["title"], fontsize=21, color=INK, fontweight="bold",
                     loc="left", pad=16)

    # --- title block ---------------------------------------------------------
    # Laid out from a list and auto-fitted rather than hand-positioned: the copy
    # gets edited often, and a headline that silently runs off the canvas is the
    # failure mode. fit_text shrinks a line until it sits inside the margin.
    # The hook leads; the answer line sits a clear step below it in size, colour
    # and prominence.
    #
    # The answer line is BUILT FROM THE DATA, never typed. A hand-written multiple
    # is exactly the thing that goes stale when the dataset is recollected, and a
    # headline that disagrees with its own chart is worse than no headline.
    billed = ", ".join(f"{p['title']} {p['overall'][0]:.2f}×" for p in panels)
    prose = ", ".join(f"{p['overall'][1]:.2f}×" for p in panels)
    answer = f"Tokens billed vs Opus 4.8: {billed}. Response text: {prose}."
    TITLE = [
        ("Is Opus getting chattier?", INK, 30, "bold"),
        (answer, INK_2, 19, "bold"),
    ]
    y = 0.958
    for line, colour, size, weight in TITLE:
        fit_text(fig, 0.055, y, line, size=size, color=colour, weight=weight)
        y -= size * 0.00172 + 0.0015          # step scales with the line's size

    sub = ("Median response per task type relative to Opus 4.8. The gap between each\n"
           "pair of bars is thinking tokens. Dashed line marks parity with Opus 4.8.")
    if default_effort is not None:
        sub += (f"\nAt its default effort, Opus 5.5 bills {default_effort[0]:.2f}× "
                f"and writes {default_effort[1]:.2f}× the text of Opus 4.8.")
    fig.text(0.055, y - 0.008, sub,
             fontsize=15, color=INK_SUB, va="top", linespacing=1.6)

    # --- legend, sitting directly above the panels ---------------------------
    axes[0].legend(handles=[Patch(facecolor=BILLED, label=BILLED_LABEL),
                            Patch(facecolor=PROSE, label=PROSE_LABEL)],
                   loc="lower left", bbox_to_anchor=(0.0, 1.08), ncol=2, frameon=False,
                   fontsize=15, labelcolor=INK, handlelength=1.1, handleheight=1.1,
                   columnspacing=1.8, borderpad=0, handletextpad=0.6)

    # --- footer --------------------------------------------------------------
    fit_text(fig, 0.055, 0.068,
             # Count what the chart shows, not what the dataset holds: it draws the
             # baseline plus one panel per arm, and the dataset has more arms.
             f"Medians from {(len(panels) + 1) * 125} responses · 25 prompts × 5 runs "
             f"per arm, {len(panels) + 1} of {n_arms} arms shown "
             "· bars compare arms at identical params "
             "(adaptive thinking, effort=high, no system prompt)",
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
