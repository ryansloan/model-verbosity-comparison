"""Boxplots for the verbosity comparison.

Form: the job is comparing DISTRIBUTIONS across a categorical split, so a grouped
boxplot is the right mark — the spec asks for the spread, not the mean.

Palette: categorical slots 1 and 2 of the reference palette, assigned in fixed
order (opus-4-8=blue, opus-5=orange) and never cycled. Validated with the skill's
validator on the light surface:
    Lightness PASS · Chroma PASS · CVD separation PASS (worst adjacent
    ΔE 24.7 protan / 32.7 tritan) · Normal-vision PASS (ΔE 33.6) · Contrast PASS
Identity is never color-alone: a legend is always present and each box carries a
direct median label.
"""

from __future__ import annotations

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patheffects as pe
from matplotlib.patches import Patch

SURFACE = "#fcfcfb"
INK_PRIMARY = "#0b0b0b"
INK_SECONDARY = "#52514e"
INK_MUTED = "#8a8880"
GRID = "#e6e5e2"

# Fixed categorical order — colour follows the entity, never its rank.
SERIES_COLORS = {
    "claude-opus-4-8": "#2a78d6",  # slot 1, blue
    "claude-opus-5": "#eb6834",   # slot 2, orange
}

CATEGORIES = ["factual", "code", "explain", "recommend", "condense"]


def _style(ax) -> None:
    ax.set_facecolor(SURFACE)
    ax.yaxis.grid(True, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(GRID)
    ax.tick_params(colors=INK_SECONDARY, labelsize=9, length=0)


def render_metric(df, metric: str, title: str, dp: int, models: list[str], out_path):
    fig, ax = plt.subplots(figsize=(9.0, 4.8), dpi=160)
    fig.patch.set_facecolor(SURFACE)
    _style(ax)

    width = 0.34
    any_data = False

    for j, model in enumerate(models):
        color = SERIES_COLORS[model]
        offset = (j - (len(models) - 1) / 2) * (width + 0.06)
        for i, cat in enumerate(CATEGORIES):
            s = df[(df.category == cat) & (df.model == model)][metric].dropna()
            if s.empty:
                continue
            any_data = True
            pos = i + offset
            ax.boxplot(
                [s.values],
                positions=[pos],
                widths=width,
                patch_artist=True,
                showfliers=True,
                # edgecolor == surface gives the 2px surface gap between adjacent fills
                boxprops=dict(facecolor=color, edgecolor=SURFACE, linewidth=1.6),
                medianprops=dict(color=SURFACE, linewidth=2.0),
                whiskerprops=dict(color=color, linewidth=1.2),
                capprops=dict(color=color, linewidth=1.2),
                flierprops=dict(marker="o", markersize=3, markerfacecolor=color,
                                markeredgecolor=SURFACE, markeredgewidth=0.5,
                                alpha=0.55),
            )
            # Selective direct label: one median value per box, in ink (never the
            # series colour). Anchored above the upper whisker rather than at the
            # median so it always sits on the surface and never on a filled box.
            q1, q3 = s.quantile(0.25), s.quantile(0.75)
            capped = s[s <= q3 + 1.5 * (q3 - q1)]
            top = capped.max() if not capped.empty else s.max()
            # A surface-coloured halo keeps the label legible if an outlier dot or
            # whisker happens to sit behind it.
            ax.annotate(
                f"{s.median():.{dp}f}",
                xy=(pos, top),
                xytext=(0, 6), textcoords="offset points",
                ha="center", fontsize=7.5, color=INK_SECONDARY, zorder=6,
                path_effects=[pe.withStroke(linewidth=2.5, foreground=SURFACE)],
            )

    if not any_data:
        plt.close(fig)
        return False

    ax.set_xticks(range(len(CATEGORIES)))
    ax.set_xticklabels(CATEGORIES, color=INK_SECONDARY, fontsize=9.5)
    ax.set_xlim(-0.6, len(CATEGORIES) - 0.4)
    ax.set_title(title, color=INK_PRIMARY, fontsize=12, pad=14, loc="left")

    ax.legend(
        handles=[Patch(facecolor=SERIES_COLORS[m], edgecolor=SURFACE, label=m)
                 for m in models],
        loc="upper left", bbox_to_anchor=(0, -0.10), ncol=len(models),
        frameon=False, fontsize=9, labelcolor=INK_SECONDARY, handlelength=1.2,
    )
    fig.text(0.99, 0.02,
             "box = IQR, line = median, whiskers = 1.5×IQR, dots = outliers; "
             "number above each box = median",
             ha="right", fontsize=7.5, color=INK_MUTED)

    fig.tight_layout()
    fig.savefig(out_path, facecolor=SURFACE, bbox_inches="tight")
    plt.close(fig)
    return True


def render_all(df, dist_metrics, models, out_dir):
    written = []
    for metric, title, dp in dist_metrics:
        path = out_dir / f"{metric}.png"
        if render_metric(df, metric, title, dp, models, path):
            written.append(path)
    return written
