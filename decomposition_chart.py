#!/usr/bin/env python
"""Token composition chart for the COGS post, three Opus releases.

Three stacked bars, Opus 4.8, Opus 5 and Opus 5.5: the mean output tokens per
response split into response text and reasoning. Two things the picture has to
carry on its own: Opus 5 added a reasoning segment on top of longer text, and Opus
5.5 shrank that reasoning segment while the text segment barely moved.

Why MEANS, not medians: a stacked bar's total must be the sum of its segments. The
identity output_tokens = text_tokens + thinking survives averaging but not the median,
so every number on this chart is an arm mean. The post prose quotes medians.

Opus 4.8 ran with adaptive thinking on but does essentially no thinking, so its
reasoning mean is a few tokens. It is plotted as measured, which renders as a
hairline, and labelled outside the bar.

Shares the themes, the text fitter and the feed-sized canvas with linkedin_chart.py
so the charts read as one set.

Usage:  python decomposition_chart.py [light] [dark]
Output: data/plots/token_composition.png, data/plots/token_composition_dark.png
"""

from __future__ import annotations

import json
import math
import sys
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.font_manager as fm
import matplotlib.pyplot as plt
import matplotlib.patheffects as pe

from linkedin_chart import THEMES, fit_text

HERE = Path(__file__).parent
STATS = HERE / "data" / "stats.json"
OUT_TMPL = "data/plots/token_composition{suffix}.png"

# --- prices ---------------------------------------------------------------------
# Output price in dollars per million tokens. Not plotted as data: used for the
# per-bar price line, the caption, and the printed median cost ratio cross-checks.
# Opus 4.8 and Opus 5 bill output at $25; Opus 5.5 at $20.
PRICE_OUT_PER_MTOK = {
    "claude-opus-4-8": 25.0,
    "claude-opus-5": 25.0,
    "claude-opus-5-5": 20.0,
}

# Left to right. The August Opus 5 arm is the post's denominator; the effort=high
# Opus 5.5 arm is the parity arm used for every generational claim.
ARMS = [
    ("claude-opus-4-8@high", "Opus 4.8"),
    ("claude-opus-5@high", "Opus 5"),
    ("claude-opus-5-5@high", "Opus 5.5"),
]

# One phrase per segment, used identically on the chart and in the writeup.
TEXT_LABEL = "Response text"
REASONING_LABEL = "Reasoning"

# The annotation uses the canned phrase only when the computed share is within this
# distance of 0.75; otherwise it states the computed fraction and warns.
CANNED_SHARE = 0.75
CANNED_TOLERANCE = 0.05

# Type scale. Four sizes, no exceptions.
TITLE_PT, SUBTITLE_PT, BODY_PT, SMALL_PT = 30, 19, 16, 13

FONT = "Montserrat"
# Montserrat ships as a variable font (Montserrat[wght].ttf). matplotlib cannot
# drive a variable axis and registers only the default instance, which is Thin, so
# every weight silently renders hairline. Static Regular and Bold instances are cut
# from the variable file once, cached here, and registered instead.
FONT_CACHE = Path.home() / ".cache" / "opus-5-verbosity" / "fonts"
FONT_WEIGHTS = {"Regular": 400, "Bold": 700}


def ink_on(fill: str) -> str:
    """Label colour for text sitting on a fill: near-black on light fills, white on
    dark ones, chosen by relative luminance so both themes get readable segments."""
    r, g, b = (int(fill[i:i + 2], 16) / 255 for i in (1, 3, 5))
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in (r, g, b)]
    lum = 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]
    return "#141414" if lum > 0.18 else "#ffffff"


def whole(v: float) -> int:
    """Whole tokens, rounding half up."""
    return int(Decimal(f"{v:.6f}").quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _arm_stats(s: dict, arm: str) -> dict:
    """Pooled mean and median over the arm's 125 responses, from stats.json."""
    dist = s["distributions"]
    out = {}
    for metric in ("text_tokens", "output_tokens", "thinking_tokens_approx"):
        block = dist[metric]["overall"].get(arm)
        if block is None:
            raise SystemExit(f"FATAL: stats.json holds no {metric} distribution for {arm!r}.")
        out[metric] = float(block["mean"])
        out[metric + "_median"] = float(block["median"])
        out["n"] = int(block["n"])
    return out


def load_composition() -> dict:
    s = json.loads(STATS.read_text())
    bars = []
    for arm, label in ARMS:
        m = _arm_stats(s, arm)
        # Reasoning is billed minus text. By linearity of the mean this must equal
        # the mean of the per-response thinking approximation; assert, don't assume.
        k = m["output_tokens"] - m["text_tokens"]
        assert math.isclose(k, m["thinking_tokens_approx"], rel_tol=0, abs_tol=1e-6), \
            f"mean billed minus mean text does not equal mean thinking for {arm}"
        # The stack reconciles by construction; assert anyway.
        assert math.isclose(m["text_tokens"] + k, m["output_tokens"], rel_tol=0, abs_tol=1e-9), \
            f"stack does not reconcile for {arm}"
        # Displayed values: each segment rounded on its own, and the displayed total
        # is the SUM of the rounded segments, not the rounded total. A reader who
        # adds the two segment labels must land on the total label on every bar.
        text_lbl, reasoning_lbl = whole(m["text_tokens"]), whole(k)
        bars.append({
            "arm": arm, "label": label, "n": m["n"],
            "text": m["text_tokens"], "reasoning": k,
            "total": m["output_tokens"], "price": PRICE_OUT_PER_MTOK[arm.split("@")[0]],
            "median_total": m["output_tokens_median"],
            "text_lbl": text_lbl, "reasoning_lbl": reasoning_lbl,
            "total_lbl": text_lbl + reasoning_lbl,
        })

    # Reasoning's share of the Opus 5 to Opus 5.5 token reduction.
    b5, b55 = bars[1], bars[2]
    share = (b5["reasoning"] - b55["reasoning"]) / (b5["total"] - b55["total"])
    if abs(share - CANNED_SHARE) <= CANNED_TOLERANCE:
        share_phrase = "about three quarters"
    else:
        share_phrase = f"about {share:.0%}"
        print(f"  WARNING: reasoning share of the token reduction is {share:.3f}, not close "
              f"to three quarters; the annotation will say {share_phrase!r}.", file=sys.stderr)

    # Median dollar ratios, the figures the post prose quotes. Cross-checks only.
    def cost(b):
        return b["median_total"] * b["price"]
    ratio_5_vs_48 = cost(bars[1]) / cost(bars[0])
    ratio_55_vs_5 = cost(bars[2]) / cost(bars[1])

    print(f"  means over {bars[0]['n']} responses per arm")
    for b in bars:
        print(f"  {b['label']:10s} text {b['text']:8.1f}  reasoning {b['reasoning']:8.1f}"
              f"  total {b['total']:8.1f} tokens   labels {b['text_lbl']:,} + "
              f"{b['reasoning_lbl']:,} = {b['total_lbl']:,}")
    print(f"  Opus 5 to 5.5 reduction {b5['total'] - b55['total']:.1f} tokens, of which reasoning "
          f"{b5['reasoning'] - b55['reasoning']:.1f} = {share:.3f} share ({share_phrase})")
    print(f"  median output cost ratios: Opus 5 vs 4.8 {ratio_5_vs_48:.2f}, "
          f"Opus 5.5 vs 5 {ratio_55_vs_5:.2f} (cross-checks, not plotted)")
    return {"bars": bars, "n": bars[0]["n"], "share": share, "share_phrase": share_phrase,
            "ratio_5_vs_48": ratio_5_vs_48, "ratio_55_vs_5": ratio_55_vs_5}


def _static_instances(variable_ttf: Path) -> list[Path]:
    """Cut static Regular/Bold instances from a variable font, cached on disk."""
    from fontTools.ttLib import TTFont
    from fontTools.varLib.instancer import instantiateVariableFont
    out = []
    FONT_CACHE.mkdir(parents=True, exist_ok=True)
    for style, wght in FONT_WEIGHTS.items():
        target = FONT_CACHE / f"{FONT}-{style}.ttf"
        if not target.exists():
            font = instantiateVariableFont(TTFont(variable_ttf), {"wght": wght})
            # Rename so matplotlib sees one family with two weights, not two families.
            for rec in font["name"].names:
                if rec.nameID in (1, 16):
                    rec.string = FONT
                elif rec.nameID in (2, 17):
                    rec.string = style
                elif rec.nameID == 4:
                    rec.string = f"{FONT} {style}"
                elif rec.nameID == 6:
                    rec.string = f"{FONT}-{style}"
            font["OS/2"].usWeightClass = wght
            font.save(target)
            print(f"  cut {target.name} from {variable_ttf.name}")
        out.append(target)
    return out


def _use_font() -> None:
    entries = [f for f in fm.fontManager.ttflist if f.name.split()[0] == FONT and f.style == "normal"]
    if not entries:
        print(f"  note: {FONT} not installed; falling back to the default sans-serif",
              file=sys.stderr)
        return
    variable = [Path(f.fname) for f in entries if "[wght]" in Path(f.fname).name]
    if variable:
        for path in _static_instances(variable[0]):
            fm.fontManager.addfont(str(path))
    plt.rcParams["font.family"] = FONT


def render(theme: str = "light") -> None:
    T = THEMES[theme]
    SURFACE, INK, INK_2, INK_SUB, INK_3 = T["SURFACE"], T["INK"], T["INK_2"], T["INK_SUB"], T["INK_3"]
    TEXT_FILL, REASONING_FILL = T["BILLED"], T["PROSE"]
    _use_font()
    d = load_composition()
    bars = d["bars"]

    fig = plt.figure(figsize=(12, 12), dpi=100)
    fig.patch.set_facecolor(SURFACE)
    fig.canvas.draw()
    ax = fig.add_axes([0.080, 0.250, 0.860, 0.560])
    ax.set_facecolor(SURFACE)

    # Three bars at 0, 1, 2 with xlim(-0.6, 2.6): equal gaps between bars and to
    # the plot edges, no reserved margin.
    width = 0.60
    xs = [0, 1, 2]
    halo = [pe.withStroke(linewidth=4, foreground=SURFACE)]
    top = max(b["total"] for b in bars)
    ymax = top * 1.18                          # headroom for the annotation
    # A reasoning segment thinner than this fraction of the axis cannot hold a
    # label and is labelled outside the bar instead.
    min_labelled = 0.06 * ymax
    first_real = next(x for x, b in zip(xs, bars) if b["reasoning"] >= min_labelled)

    for x, b in zip(xs, bars):
        ax.bar(x, b["text"], width=width, color=TEXT_FILL, zorder=3,
               edgecolor=SURFACE, linewidth=2)
        ax.bar(x, b["reasoning"], bottom=b["text"], width=width, color=REASONING_FILL,
               zorder=3, edgecolor=SURFACE, linewidth=2)

        # Text segment: value, plus the name on the first bar (which replaces a legend).
        y_c = b["text"] / 2
        if x == xs[0]:
            ax.text(x, y_c, TEXT_LABEL, ha="center", va="bottom", fontsize=SMALL_PT,
                    color=ink_on(TEXT_FILL), zorder=6)
            ax.text(x, y_c, f"{b['text_lbl']:,}", ha="center", va="top", fontsize=BODY_PT,
                    color=ink_on(TEXT_FILL), zorder=6)
        else:
            ax.text(x, y_c, f"{b['text_lbl']:,}", ha="center", va="center", fontsize=BODY_PT,
                    color=ink_on(TEXT_FILL), zorder=6)

        # Reasoning segment: inside when it is tall enough, otherwise named and
        # valued just above the bar. The first bar with a labelled segment names it.
        total_offset = 8
        if b["reasoning"] >= min_labelled:
            y_c = b["text"] + b["reasoning"] / 2
            if x == first_real:
                ax.text(x, y_c, REASONING_LABEL, ha="center", va="bottom", fontsize=SMALL_PT,
                        color=ink_on(REASONING_FILL), zorder=6)
                ax.text(x, y_c, f"{b['reasoning_lbl']:,}", ha="center", va="top",
                        fontsize=BODY_PT, color=ink_on(REASONING_FILL), zorder=6)
            else:
                ax.text(x, y_c, f"{b['reasoning_lbl']:,}", ha="center", va="center",
                        fontsize=BODY_PT, color=ink_on(REASONING_FILL), zorder=6)
        else:
            ax.annotate(f"{REASONING_LABEL} {f"{b['reasoning_lbl']:,}"}", xy=(x, b["total"]), xytext=(0, 6),
                        textcoords="offset points", ha="center", va="bottom",
                        fontsize=SMALL_PT, color=INK_SUB, zorder=6, path_effects=halo)
            total_offset = 6 + SMALL_PT + 6

        ax.annotate(f"{b['total_lbl']:,}", xy=(x, b["total"]), xytext=(0, total_offset),
                    textcoords="offset points", ha="center", va="bottom", fontsize=BODY_PT,
                    fontweight="bold", color=INK, zorder=6, path_effects=halo)

        # Price line under the model label, in the same small muted type.
        ax.text(x, -0.075, f"\\${b['price']:.0f}/MTok output", transform=ax.get_xaxis_transform(),
                ha="center", va="top", fontsize=SMALL_PT, color=INK_3, zorder=6)

    # One annotation, on the Opus 5 to Opus 5.5 transition, sitting in the headroom
    # above the Opus 5.5 bar with an elbow leader down to its reasoning segment.
    b55, x55 = bars[2], xs[2]
    y_seg = b55["text"] + b55["reasoning"] / 2
    x_note = x55 - 0.05
    y_note = ymax * 0.965
    ax.text(x_note, y_note, f"Reasoning accounts for {d['share_phrase']}\nof the Opus 5 to 5.5 reduction",
            ha="center", va="top", fontsize=SMALL_PT, color=INK_2, linespacing=1.45, zorder=6)
    x_elbow = x55 + width / 2 + 0.10
    y_note_bottom = y_note - 0.085 * ymax
    ax.plot([x_elbow, x_elbow, x55 + width / 2 + 0.03], [y_note_bottom, y_seg, y_seg],
            color=INK_3, linewidth=1.2, zorder=5, solid_joinstyle="miter")

    # No y-axis and no gridlines: every value is printed on the bars. A single
    # hairline baseline is kept so the bars visibly stand on zero.
    ax.set_xticks(xs)
    ax.set_xticklabels([b["label"] for b in bars], fontsize=BODY_PT, color=INK)
    ax.set_yticks([])
    ax.set_xlim(-0.6, 2.6)
    ax.set_ylim(0, ymax)
    for sp in ax.spines.values():
        sp.set_visible(False)
    ax.axhline(0, color=INK_3, linewidth=1.0, zorder=2)
    ax.tick_params(length=0, pad=10)

    # --- title block ---------------------------------------------------------------
    TITLE = [
        ("Response text vs reasoning across three Opus models", INK, TITLE_PT, "bold"),
        ("Mean output tokens have increased since 4.8", INK_2, SUBTITLE_PT, "bold"),
    ]
    y = 0.958
    for line, colour, size, weight in TITLE:
        fit_text(fig, 0.055, y, line, size=size, color=colour, weight=weight)
        y -= size * 0.00172 + 0.0015

    # --- caption and footer ----------------------------------------------------------
    fit_text(fig, 0.055, 0.128,
             f"Means over {d['n']} responses per arm, 25 prompts x 5 runs, matched effort, "
             "adaptive thinking on every arm.",
             size=SMALL_PT, color=INK_3, weight="normal")
    fig.text(0.055, 0.058, "blog.fullrankllc.com", fontsize=SMALL_PT, color=INK_3, va="top")

    out = HERE / OUT_TMPL.format(suffix="" if theme == "light" else f"_{theme}")
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, facecolor=SURFACE)
    plt.close(fig)
    print(f"Wrote {out}  [{theme}]")


if __name__ == "__main__":
    for th in (sys.argv[1:] or ["light", "dark"]):
        render(th)
