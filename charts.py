from io import BytesIO
from datetime import datetime
from collections import defaultdict

import numpy as np
# Figure (not pyplot): no GUI window, and safe to use from the bot's handler threads
from matplotlib.figure import Figure
from matplotlib.patches import FancyBboxPatch
from matplotlib.ticker import FuncFormatter

# category colours in a fixed order, so each category keeps its colour in every chart
# (the order is chosen so neighbouring colours stay distinct for colour-blind readers)
SLOT_COLOURS = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
OTHER_COLOUR = "#9c9c9c"
# text on a slice: white, except dark on the yellow slot
DARK_TEXT_ON = {"#f2a600"}

INK = "#191919"        # titles and values
INK_SOFT = "#666666"   # axis labels, legend amounts, subtitle
GRID = "#e7e7e7"
BASELINE = "#c2c2c2"

# slices smaller than this don't get a % printed on them (the legend still has it)
MIN_LABELLED_SHARE = 0.06


def _short(name, limit=20):
    # a hand-typed category name can be long: cut it so it can't run off the image
    return name if len(name) <= limit else name[:limit - 1] + "…"


def _date_range(expenses):
    # "1–18 Dec 2026" (or "28 Nov – 18 Dec 2026") from the timestamps that parse, or ""
    dates = []
    for exp in expenses:
        try:
            dates.append(datetime.strptime(exp["TIMESTAMP"][:10], "%Y-%m-%d"))
        except ValueError:
            pass
    if not dates:
        return ""
    first, last = min(dates), max(dates)
    if first.date() == last.date():
        return f"{last:%-d %b %Y}"
    if (first.year, first.month) == (last.year, last.month):
        return f"{first:%-d}–{last:%-d %b %Y}"
    if first.year == last.year:
        return f"{first:%-d %b} – {last:%-d %b %Y}"
    return f"{first:%-d %b %Y} – {last:%-d %b %Y}"


def _colours(names, known):
    # each known category always has its own slot (Food is always blue, even in a month
    # with no food); other names take the slots after those, alphabetically, and any
    # past the 8th slot are folded into "Other"
    colours = {name: SLOT_COLOURS[i] for i, name in enumerate(known[:len(SLOT_COLOURS)])}
    free = SLOT_COLOURS[len(colours):]
    extra = sorted(name for name in names if name not in colours)
    colours.update(zip(extra, free))
    fold = set(extra[len(free):])
    order = [name for name in known if name in names] + [name for name in extra if name not in fold]
    return order, colours, fold


def spending_chart(expenses, known_categories):
    """PNG of the sheet's spending by category: each category's share (pie) and amount (bars).

    The sheet is cleared every month, so this covers everything in it, without splitting by month.
    expenses: dicts with AMOUNT, CATEGORY and TIMESTAMP ("YYYY-MM-DD HH:MM:SS"), as sheets.py reads them
    known_categories: category names in their usual order, so colours never change
    Returns a BytesIO, or None if there's nothing positive to draw.
    """
    totals, counts = defaultdict(float), defaultdict(int)
    for exp in expenses:
        name = exp["CATEGORY"] or "(no category)"
        totals[name] += exp["AMOUNT"]
        counts[name] += 1
    totals = {name: amount for name, amount in totals.items() if amount > 0}
    if not totals:
        return None

    order, colours, fold = _colours(set(totals), list(known_categories))
    if fold:
        totals["Other"] = sum(totals.pop(name) for name in fold)
        counts["Other"] = sum(counts[name] for name in fold)
        order.append("Other")
        colours["Other"] = OTHER_COLOUR

    grand_total = sum(totals.values())
    subtitle = f"${grand_total:,.2f} across {len(expenses)} expenses"
    if dates := _date_range(expenses):
        subtitle += f" · {dates}"

    fig = Figure(figsize=(7, 8), dpi=150, facecolor="white")
    fig.text(0.06, 0.95, "Spending breakdown", fontsize=18, fontweight="bold", color=INK)
    fig.text(0.06, 0.915, subtitle, fontsize=11, color=INK_SOFT)

    # --- pie: each category's share, largest slice first, clockwise from the top
    pie_ax = fig.add_axes([0.04, 0.5, 0.48, 0.38])
    ranked = sorted((name for name in order if name in totals), key=lambda n: totals[n], reverse=True)
    values = np.array([totals[n] for n in ranked])
    shares = values / values.sum()
    wedges, _ = pie_ax.pie(
        values, colors=[colours[n] for n in ranked], startangle=90, counterclock=False,
        wedgeprops={"edgecolor": "white", "linewidth": 2},
    )
    for wedge, share, name in zip(wedges, shares, ranked):
        if share < MIN_LABELLED_SHARE:
            continue
        angle = np.deg2rad((wedge.theta1 + wedge.theta2) / 2)
        radius = 0 if len(ranked) == 1 else 0.62  # a whole circle: label the middle
        pie_ax.text(radius * np.cos(angle), radius * np.sin(angle), f"{share:.0%}",
                    ha="center", va="center", fontsize=11, fontweight="bold",
                    color=INK if colours[name] in DARK_TEXT_ON else "white")
    pie_ax.set_aspect("equal")

    # legend beside the pie: name and share, in the same order as the slices
    # (the amounts are on the bars below)
    legend_ax = fig.add_axes([0.56, 0.5, 0.4, 0.38])
    legend_ax.axis("off")
    rows = len(ranked)
    for i, (name, value, share) in enumerate(zip(ranked, values, shares)):
        y = 0.5 + (rows - 1) * 0.09 - i * 0.18
        legend_ax.add_patch(_swatch(0.02, y, colours[name], legend_ax))
        legend_ax.text(0.12, y + 0.025, _short(name), fontsize=11, color=INK, va="center")
        legend_ax.text(0.12, y - 0.045, f"{share:.1%} of spending", fontsize=10, color=INK_SOFT, va="center")
    legend_ax.set_xlim(0, 1)
    legend_ax.set_ylim(0, 1)

    # --- horizontal bars: each category's amount, largest at the top (same order as the pie)
    # wide left margin: the category names sit there
    bar_ax = fig.add_axes([0.27, 0.07, 0.69, 0.33])
    # at least 4 rows of space, filled from the top, so bars keep the same thickness
    rows = max(len(ranked), 4)
    y = np.arange(rows - len(ranked), rows)[::-1]
    bar_ax.barh(y, values, height=0.5, color=[colours[n] for n in ranked], zorder=3)
    top = values.max()
    for yi, name, value in zip(y, ranked, values):
        count = counts[name]
        bar_ax.text(value + top * 0.02, yi, f"${value:,.2f}", ha="left", va="center",
                    fontsize=10, fontweight="bold", color=INK)
        bar_ax.text(value + top * 0.02, yi - 0.36, f"{count} expense{'s' if count != 1 else ''}",
                    ha="left", va="center", fontsize=8.5, color=INK_SOFT)

    bar_ax.set_title("By category", loc="left", fontsize=13, fontweight="bold", color=INK, pad=12)
    bar_ax.set_yticks(y, [_short(name) for name in ranked])
    bar_ax.set_xlim(0, top * 1.3)  # room for the amount labels
    bar_ax.set_ylim(-0.7, rows - 0.4)
    bar_ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f"${v:,.0f}"))
    bar_ax.grid(axis="x", color=GRID, linewidth=0.8, zorder=0)
    bar_ax.tick_params(axis="x", colors=INK_SOFT, labelsize=9, length=0)
    bar_ax.tick_params(axis="y", colors=INK, labelsize=11, length=0)
    for side in ("top", "right", "bottom"):
        bar_ax.spines[side].set_visible(False)
    bar_ax.spines["left"].set_color(BASELINE)

    buf = BytesIO()
    fig.savefig(buf, format="png", facecolor="white")
    buf.seek(0)
    buf.name = "spending.png"
    return buf


def _swatch(x, y, colour, ax):
    return FancyBboxPatch((x, y - 0.035), 0.06, 0.07, boxstyle="round,pad=0,rounding_size=0.012",
                          facecolor=colour, edgecolor="none", transform=ax.transAxes)
