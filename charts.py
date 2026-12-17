from io import BytesIO
from datetime import datetime
from collections import defaultdict

import numpy as np
# Figure (not pyplot): no GUI window, and safe to use from the bot's handler threads
from matplotlib.figure import Figure
from matplotlib.gridspec import GridSpec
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

MONTHS_SHOWN = 6
# slices smaller than this don't get a % printed on them (the legend still has it)
MIN_LABELLED_SHARE = 0.06


def _months_back(now, count):
    # the last `count` calendar months, oldest first, ending with now's month: [(2026, 7), ...]
    year, month = now.year, now.month
    months = []
    for _ in range(count):
        months.append((year, month))
        year, month = (year, month - 1) if month > 1 else (year - 1, 12)
    return months[::-1]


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


def spending_chart(expenses, known_categories, now):
    """PNG of all-time spending by category (pie) and the last 6 months (stacked bars).

    expenses: dicts with AMOUNT, CATEGORY and TIMESTAMP ("YYYY-MM-DD HH:MM:SS"), as sheets.py reads them
    known_categories: category names in their usual order, so colours never change
    now: a datetime in the bot's timezone, to pick the months
    Returns a BytesIO, or None if there's nothing positive to draw.
    """
    totals = defaultdict(float)
    for exp in expenses:
        totals[exp["CATEGORY"] or "(no category)"] += exp["AMOUNT"]
    totals = {name: amount for name, amount in totals.items() if amount > 0}
    if not totals:
        return None

    order, colours, fold = _colours(set(totals), list(known_categories))
    if fold:
        totals["Other"] = sum(totals.pop(name) for name in fold)
        order.append("Other")
        colours["Other"] = OTHER_COLOUR

    def category_of(exp):
        name = exp["CATEGORY"] or "(no category)"
        return "Other" if name in fold else name

    grand_total = sum(totals.values())

    fig = Figure(figsize=(7, 9), dpi=150, facecolor="white")
    grid = GridSpec(2, 2, figure=fig, height_ratios=[0.9, 1], width_ratios=[1.1, 1],
                    left=0.1, right=0.96, top=0.9, bottom=0.07, hspace=0.25, wspace=0.05)
    fig.text(0.06, 0.95, "Spending breakdown", fontsize=18, fontweight="bold", color=INK)
    fig.text(0.06, 0.918, f"All time: ${grand_total:,.2f} across {len(expenses)} expenses",
             fontsize=11, color=INK_SOFT)

    # --- pie: share of all-time spending, largest slice first, clockwise from the top
    pie_ax = fig.add_subplot(grid[0, 0])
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

    # legend beside the pie: name, amount and share, in the same order as the slices
    legend_ax = fig.add_subplot(grid[0, 1])
    legend_ax.axis("off")
    rows = len(ranked)
    for i, (name, value, share) in enumerate(zip(ranked, values, shares)):
        y = 0.5 + (rows - 1) * 0.09 - i * 0.18
        legend_ax.add_patch(_swatch(0.02, y, colours[name], legend_ax))
        legend_ax.text(0.12, y + 0.025, name, fontsize=11, color=INK, va="center")
        legend_ax.text(0.12, y - 0.045, f"${value:,.2f} · {share:.0%}", fontsize=10, color=INK_SOFT, va="center")
    legend_ax.set_xlim(0, 1)
    legend_ax.set_ylim(0, 1)

    # --- stacked bars: spending per month, by category
    months = _months_back(now, MONTHS_SHOWN)
    month_index = {f"{y:04d}-{m:02d}": i for i, (y, m) in enumerate(months)}
    category_index = {name: i for i, name in enumerate(order)}
    grid_values = np.zeros((len(order), len(months)))
    for exp in expenses:
        col = month_index.get(exp["TIMESTAMP"][:7])
        row = category_index.get(category_of(exp))
        if col is not None and row is not None:
            grid_values[row, col] += exp["AMOUNT"]
    grid_values = np.clip(grid_values, 0, None)  # a hand-typed refund can't make a bar go below 0
    bottoms = np.vstack([np.zeros(len(months)), np.cumsum(grid_values, axis=0)[:-1]])
    month_totals = grid_values.sum(axis=0)

    bar_ax = fig.add_subplot(grid[1, :])
    x = np.arange(len(months))
    for row, name in enumerate(order):
        if grid_values[row].any():
            bar_ax.bar(x, grid_values[row], bottom=bottoms[row], width=0.5,
                       color=colours[name], edgecolor="white", linewidth=1.5, zorder=3)
    top = month_totals.max()
    for xi, total in zip(x, month_totals):
        if total > 0:
            bar_ax.text(xi, total + top * 0.02, f"${total:,.0f}", ha="center", va="bottom",
                        fontsize=10, color=INK)

    bar_ax.set_title(f"Last {MONTHS_SHOWN} months", loc="left", fontsize=13, fontweight="bold",
                     color=INK, pad=14)
    bar_ax.set_xticks(x, [datetime(y, m, 1).strftime("%b\n%Y" if m == 1 or i == 0 else "%b")
                          for i, (y, m) in enumerate(months)])
    bar_ax.set_ylim(0, top * 1.15 if top > 0 else 1)
    bar_ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"${v:,.0f}"))
    bar_ax.grid(axis="y", color=GRID, linewidth=0.8, zorder=0)
    bar_ax.tick_params(colors=INK_SOFT, labelsize=10, length=0)
    for side in ("top", "right", "left"):
        bar_ax.spines[side].set_visible(False)
    bar_ax.spines["bottom"].set_color(BASELINE)
    if top == 0:
        bar_ax.text(0.5, 0.5, "No dated expenses in these months", transform=bar_ax.transAxes,
                    ha="center", va="center", fontsize=11, color=INK_SOFT)

    buf = BytesIO()
    fig.savefig(buf, format="png", facecolor="white")
    buf.seek(0)
    buf.name = "spending.png"
    return buf


def _swatch(x, y, colour, ax):
    return FancyBboxPatch((x, y - 0.035), 0.06, 0.07, boxstyle="round,pad=0,rounding_size=0.012",
                          facecolor=colour, edgecolor="none", transform=ax.transAxes)
