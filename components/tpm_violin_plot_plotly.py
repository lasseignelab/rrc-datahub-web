"""
tpm_violin_plot_plotly.py

Plotly equivalent of plot_tpm_violin() from tpm_violin_plot.py.
Returns a go.Figure, making it directly usable in a Dash app via dcc.Graph.

Data preparation (melt_nfcore_tpm) is shared with the original module —
import it from tpm_violin_plot.py as usual.
"""

from __future__ import annotations

import textwrap
from collections.abc import Sequence

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from scipy import stats

DEFAULT_COLORS = [
    "#66c2a5",
    "#fc8d62",
    "#8da0cb",
    "#e78ac3",
    "#a6d854",
]


# How close, in px, the pointer must be to a sample's point to hover it.
HOVER_DISTANCE_PX = 3

# Whiskers reach the furthest sample within this many IQRs of the box
# (Plotly's own rule for box plots).
WHISKER_IQR_MULTIPLE = 1.5


def quartiles(values: Sequence[float] | pd.Series) -> tuple[float, float, float]:
    """Return (Q1, median, Q3), interpolated linearly between samples.

    This is pandas' default method, the same as R's ``quantile(type = 7)``.
    The violin plot, summary table and CSV all use it; Plotly's own quartiles
    (R's type 5) differ, most visibly in small groups.
    """
    q1, median, q3 = pd.Series(values, dtype=float).quantile([0.25, 0.5, 0.75])
    return float(q1), float(median), float(q3)


def _box_summary(values: np.ndarray) -> dict[str, list[float]]:
    """Return the ``go.Box`` arguments that draw one group's box.

    They are lists because Plotly takes one entry per box. An empty group
    gives empty lists, which draw nothing.
    """
    if len(values) == 0:
        return {"q1": [], "median": [], "q3": [], "lowerfence": [], "upperfence": []}
    q1, median, q3 = quartiles(values)
    reach = WHISKER_IQR_MULTIPLE * (q3 - q1)
    # An interpolated quartile can lie beyond every sample within reach; the
    # whisker then ends at the box rather than inside it.
    lower = min(q1, float(values[values >= q1 - reach].min()))
    upper = max(q3, float(values[values <= q3 + reach].max()))
    return {
        "q1": [q1],
        "median": [median],
        "q3": [q3],
        "lowerfence": [lower],
        "upperfence": [upper],
    }


def _wrap_group_label(label: str, width: int = 20) -> str:
    """Wrap long group labels without removing any of their text."""
    return "<br>".join(
        textwrap.wrap(
            str(label),
            width=width,
            break_long_words=True,
            break_on_hyphens=False,
        )
    )


def plot_tpm_violin_plotly(
    data: pd.DataFrame,
    group_col: str,
    value_col: str = "TPM",
    group_order: Sequence[str] | None = None,
    palette: dict | list | None = None,
    log_scale: bool = True,
    pseudocount: float = 1.0,
    point_size: float = 5.0,
    point_opacity: float = 0.7,
    jitter: float = 0.3,
    title: str | None = None,
    show_n: bool = True,
    show_stats: bool = False,
    group_label: str | None = None,
    dataset_accession: str | None = None,
) -> go.Figure:
    """Build a violin + box + jittered-points figure of TPM by group.

    The title is the main line (``title``) with a smaller subtitle line
    beneath it holding the dataset accession and, when ``show_stats`` is
    True, the test name and p-value. The test is picked from the number of
    groups plotted (see ``select_stat_test``).
    """
    data = data.dropna(subset=[group_col, value_col]).copy()

    if group_order is None:
        group_order = sorted(data[group_col].unique())
    group_order = list(group_order)

    colors = _resolve_palette(palette, group_order)

    plot_col = value_col
    ylabel = value_col
    if log_scale:
        plot_col = f"_log10_{value_col}"
        data[plot_col] = np.log10(data[value_col] + pseudocount)
        ylabel = f"log10({value_col} + {pseudocount})"

    fig = go.Figure()

    for i, group in enumerate(group_order):
        grp_data = data.loc[data[group_col] == group, plot_col].values
        color = colors[i]
        n = len(grp_data)
        name = f"{group} (n={n})" if show_n else group

        fig.add_trace(
            go.Violin(
                x=np.full(n, i),
                y=grp_data,
                name=name,
                side="both",
                line_color=color,
                fillcolor=color,
                opacity=0.45,
                points=False,
                box_visible=False,
                meanline_visible=False,
                spanmode="hard",
                showlegend=True,
            )
        )

        fig.add_trace(
            go.Box(
                x=[i] if n else [],
                **_box_summary(grp_data),
                name=name,
                marker_color=color,
                line_color="black",
                fillcolor="white",
                width=0.12,
                boxpoints=False,
                showlegend=False,
            )
        )

        x_jittered = i + np.random.default_rng(42 + i).uniform(
            -jitter,
            jitter,
            n,
        )
        fig.add_trace(
            go.Scatter(
                x=x_jittered,
                y=grp_data,
                mode="markers",
                marker={"color": "black", "size": point_size, "opacity": point_opacity},
                name=name,
                showlegend=False,
            )
        )

    stat_label = (
        stat_summary(data, group_col, value_col, group_order) if show_stats else None
    )
    full_title = build_title(title, dataset_accession, stat_label)

    axis_label = group_label if group_label is not None else group_col

    # Wrap long group labels while preserving their full names.
    wrapped_group_order = [_wrap_group_label(str(group)) for group in group_order]

    # Plotly sizes the bottom margin (automargin) so the wrapped labels, the
    # axis title and the legend never overlap, however many lines the labels
    # need or however narrow the plot gets.
    fig.update_layout(
        title={"text": full_title, "x": 0.05, "xanchor": "left"},
        xaxis={
            "title": {"text": axis_label, "standoff": 12},
            "automargin": True,
            "tickmode": "array",
            "tickvals": list(range(len(group_order))),
            "ticktext": wrapped_group_order,
        },
        yaxis_title=ylabel,
        violingap=0.3,
        violinmode="overlay",
        boxmode="overlay",
        plot_bgcolor="white",
        paper_bgcolor="white",
        # Anchored to the bottom of the figure, not the plot area, so the
        # legend stays below the axis title at every size.
        legend={
            "title_text": axis_label,
            "orientation": "h",
            "yref": "container",
            "yanchor": "bottom",
            "y": 0,
            "xanchor": "left",
            "x": 0,
        },
        font={"family": "Arial", "size": 13},
        autosize=True,
        margin={"b": 40},
        # A point shows its own value on hover, the rest of the violin the
        # group's summary (assets/plot_tooltip.js). Plotly's default of 20 px
        # lets points claim nearly the whole violin, hiding the summary.
        hoverdistance=HOVER_DISTANCE_PX,
    )
    fig.update_xaxes(showgrid=False, linecolor="black", ticks="outside")
    fig.update_yaxes(
        showgrid=True,
        gridcolor="#eeeeee",
        linecolor="black",
        ticks="outside",
    )

    return fig


# Middle dot between the pieces of the subtitle line.
SUBTITLE_SEPARATOR = " \u00b7 "


def build_title(
    title: str | None,
    dataset_accession: str | None = None,
    stat_label: str | None = None,
) -> str:
    """Return the plot title: a main line plus an optional subtitle line.

    The subtitle joins the dataset accession and the statistics summary with
    a middle dot, e.g. ``Dataset PRJNA123456 · Mann-Whitney U, p=0.012``.
    Plotly renders the ``<sup>`` text smaller, which keeps the p-value out of
    the main heading. With neither extra, the title is returned unchanged.
    """
    main = title or ""
    parts = []
    if dataset_accession:
        parts.append(f"Dataset {dataset_accession}")
    if stat_label:
        parts.append(stat_label)
    if not parts:
        return main
    subtitle = "<sup>" + SUBTITLE_SEPARATOR.join(parts) + "</sup>"
    return f"{main}<br>{subtitle}" if main else subtitle


def _resolve_palette(palette: dict | list | None, group_order: list) -> list:
    if palette is None:
        return [
            DEFAULT_COLORS[i % len(DEFAULT_COLORS)] for i in range(len(group_order))
        ]
    if isinstance(palette, dict):
        return [
            palette.get(g, DEFAULT_COLORS[i % len(DEFAULT_COLORS)])
            for i, g in enumerate(group_order)
        ]
    return list(palette)


STAT_TEST_NAMES = {
    "mannwhitney": "Mann-Whitney U",
    "kruskal": "Kruskal-Wallis",
}


def select_stat_test(n_groups: int) -> str | None:
    """Return the test key for ``n_groups`` groups, or None if fewer than 2.

    2 groups -> Mann-Whitney U; 3 or more -> Kruskal-Wallis.
    """
    if n_groups < 2:
        return None
    if n_groups == 2:
        return "mannwhitney"
    return "kruskal"


def stat_summary(
    data: pd.DataFrame,
    group_col: str,
    value_col: str,
    group_order: Sequence[str],
) -> str:
    """Pick and run the test for the plotted groups; return a short summary.

    Used for both the plot title and the Analysis page caption. Both tests are
    rank-based, so raw and log-transformed values give the same p-value.
    """
    test_name, pval = stat_result(data, group_col, value_col, group_order)
    if test_name is None:
        return "statistics need 2 or more groups"
    if pval is None:
        return f"{test_name}: p-value not computable"
    return f"{test_name}, p={pval:.3g}"


def stat_result(
    data: pd.DataFrame,
    group_col: str,
    value_col: str,
    group_order: Sequence[str],
) -> tuple[str | None, float | None]:
    """Pick and run the test for the plotted groups; return (name, p-value).

    The name is None with fewer than 2 groups. The p-value is None when the
    test cannot be computed (e.g. every value identical). Shared by the plot
    title, the Analysis page captions and the CSV download so they always agree.
    """
    group_order = list(group_order)
    stat_test = select_stat_test(len(group_order))
    if stat_test is None:
        return None, None
    pval = _run_stat_test(data, group_col, value_col, group_order, stat_test)
    if pval is None or np.isnan(pval):
        pval = None
    return STAT_TEST_NAMES[stat_test], pval


def _run_stat_test(
    data: pd.DataFrame,
    group_col: str,
    value_col: str,
    group_order: list,
    stat_test: str,
) -> float | None:
    """Run ``stat_test`` across the groups; None if scipy cannot compute it."""
    groups = [data.loc[data[group_col] == g, value_col].values for g in group_order]
    try:
        if stat_test == "mannwhitney":
            _, p = stats.mannwhitneyu(groups[0], groups[1], alternative="two-sided")
            return float(p)
        if stat_test == "kruskal":
            # Raises ValueError when every value is identical (e.g. all TPM 0).
            _, p = stats.kruskal(*groups)
            return float(p)
    except ValueError:
        return None
    raise ValueError(
        f"Unknown stat_test: {stat_test!r}. Use 'mannwhitney' or 'kruskal'."
    )
