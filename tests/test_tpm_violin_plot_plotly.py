"""Tests for components/tpm_violin_plot_plotly.py: stats tests and quartiles."""

from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from dash import Dash, dcc, html
from dash.testing.wait import until
from selenium.webdriver.common.action_chains import ActionChains

from components.tpm_violin_plot_plotly import (
    plot_tpm_violin_plotly,
    select_stat_test,
    stat_result,
)

ASSETS_DIR = Path(__file__).resolve().parent.parent / "assets"
FIRST_POINT = "#expression-plot .scatterlayer .point"


def _title(fig):
    """Return the figure's title text."""
    return fig.to_dict()["layout"]["title"]["text"]


def _make_data(groups):
    """Build a TPM table with five distinct values per group."""
    rows = []
    for offset, group in enumerate(groups):
        for i in range(5):
            rows.append({"genotype": group, "TPM": float(offset * 10 + i)})
    return pd.DataFrame(rows)


@pytest.mark.parametrize(
    "n_groups, expected",
    [(0, None), (1, None), (2, "mannwhitney"), (3, "kruskal"), (5, "kruskal")],
)
def test_select_stat_test_by_group_count(n_groups, expected):
    """Two groups use Mann-Whitney U, three or more Kruskal-Wallis."""
    assert select_stat_test(n_groups) == expected


def test_two_groups_title_names_mann_whitney():
    """Two groups add the Mann-Whitney U name and p-value to the title."""
    fig = plot_tpm_violin_plotly(
        _make_data(["WT", "KO"]), group_col="genotype", title="Pkd2", show_stats=True
    )
    assert _title(fig).startswith("Pkd2<br><sup>Mann-Whitney U, p=")


def test_three_groups_title_names_kruskal_wallis():
    """Three groups add the Kruskal-Wallis name and p-value to the title."""
    fig = plot_tpm_violin_plotly(
        _make_data(["WT", "HET", "KO"]),
        group_col="genotype",
        title="Pkd2",
        show_stats=True,
    )
    assert _title(fig).startswith("Pkd2<br><sup>Kruskal-Wallis, p=")


def test_one_group_title_explains_no_test():
    """A single group gets a note instead of a test."""
    fig = plot_tpm_violin_plotly(
        _make_data(["WT"]), group_col="genotype", title="Pkd2", show_stats=True
    )
    assert _title(fig) == "Pkd2<br><sup>statistics need 2 or more groups</sup>"


def test_identical_values_do_not_crash():
    """All-identical values (e.g. all TPM 0) report a non-computable p-value."""
    data = pd.DataFrame({"genotype": ["WT", "HET", "KO"] * 3, "TPM": [0.0] * 9})
    fig = plot_tpm_violin_plotly(
        data, group_col="genotype", title="Pkd2", show_stats=True
    )
    assert "Kruskal-Wallis: p-value not computable" in _title(fig)


def test_stats_off_leaves_title_unchanged():
    """With show_stats False the title is just the gene."""
    fig = plot_tpm_violin_plotly(
        _make_data(["WT", "KO"]), group_col="genotype", title="Pkd2"
    )
    assert _title(fig) == "Pkd2"


def test_dataset_accession_in_subtitle():
    """The dataset accession appears on the subtitle line under the title."""
    fig = plot_tpm_violin_plotly(
        _make_data(["WT", "KO"]),
        group_col="genotype",
        title="Pkd2 expression by group",
        dataset_accession="PRJNA123456",
    )
    assert _title(fig) == "Pkd2 expression by group<br><sup>Dataset PRJNA123456</sup>"


def test_accession_and_stats_share_subtitle():
    """Accession and p-value sit together on the subtitle, not the main line."""
    fig = plot_tpm_violin_plotly(
        _make_data(["WT", "KO"]),
        group_col="genotype",
        title="Pkd2 expression by group",
        dataset_accession="PRJNA123456",
        show_stats=True,
    )
    main, subtitle = _title(fig).split("<br>")
    assert main == "Pkd2 expression by group"
    assert subtitle.startswith("<sup>Dataset PRJNA123456 \u00b7 Mann-Whitney U, p=")


def test_stat_result_returns_name_and_pvalue():
    """Two groups -> Mann-Whitney U with a numeric p-value."""
    name, pval = stat_result(_make_data(["A", "B"]), "genotype", "TPM", ["A", "B"])
    assert name == "Mann-Whitney U"
    assert pval == pytest.approx(0.00794, abs=1e-5)


def test_stat_result_single_group_has_no_test():
    """Fewer than 2 groups -> no test name and no p-value."""
    assert stat_result(_make_data(["A"]), "genotype", "TPM", ["A"]) == (None, None)


def test_stat_result_identical_values_not_computable():
    """Kruskal-Wallis on all-identical values -> name but no p-value."""
    data = pd.DataFrame({"genotype": ["A", "B", "C"] * 3, "TPM": [0.0] * 9})
    name, pval = stat_result(data, "genotype", "TPM", ["A", "B", "C"])
    assert name == "Kruskal-Wallis"
    assert pval is None


# --- Quartiles ---------------------------------------------------------------


def _box(values):
    """Return the box trace drawn for one group with these TPM values."""
    data = pd.DataFrame({"genotype": "WT", "TPM": values})
    fig = plot_tpm_violin_plotly(data, group_col="genotype")
    return next(trace for trace in fig.data if trace.type == "box")


@pytest.mark.parametrize("tpm", [[9.0, 99.0], [0.0, 3.0, 8.0, 20.0, 70.0]])
def test_box_quartiles_match_pandas_for_small_groups(tpm):
    """With 2 and 5 samples, the box is drawn from pandas' quartiles."""
    log_tpm = np.log10(pd.Series(tpm) + 1)
    box = _box(tpm)
    assert box.q1[0] == pytest.approx(log_tpm.quantile(0.25))
    assert box.median[0] == pytest.approx(log_tpm.median())
    assert box.q3[0] == pytest.approx(log_tpm.quantile(0.75))
    # Plotly recomputes the quartiles with its own method if given samples.
    assert box.y is None


def test_two_sample_quartiles_are_interpolated():
    """log10(TPM + 1) of 1 and 2 gives 1.25 and 1.75, not 1 and 2."""
    box = _box([9.0, 99.0])
    assert (box.q1[0], box.q3[0]) == pytest.approx((1.25, 1.75))
    assert (box.lowerfence[0], box.upperfence[0]) == pytest.approx((1.0, 2.0))


def test_whiskers_stop_before_outliers():
    """A sample over 1.5 IQR from the box is left outside the whisker."""
    box = _box([9.0, 10.0, 11.0, 12.0, 9999.0])
    assert box.lowerfence[0] == pytest.approx(1.0)
    # 12 TPM is the highest sample within reach.
    assert box.upperfence[0] == pytest.approx(np.log10(13))


def test_group_without_samples_does_not_crash():
    """A group in the order but not in the data gets an empty box."""
    fig = plot_tpm_violin_plotly(
        _make_data(["WT"]), group_col="genotype", group_order=["WT", "KO"]
    )
    boxes = [trace for trace in fig.data if trace.type == "box"]
    assert len(boxes[0].q1) == 1
    assert len(boxes[1].q1) == 0


# --- Hover tooltip (assets/plot_tooltip.js) ----------------------------------


def test_hover_tooltip_is_not_cut_off_on_a_narrow_plot(dash_duo):
    """On a plot as narrow as at 400% zoom, the hover text is all readable.

    A violin shows its group's summary; a point shows only its own value.

    Plotly's own labels do not wrap, so the plot's edges cut them off. Uses a
    small app with the real assets, since CI has no database to draw from.
    """
    groups = ["BICC1_KO; HEK293T", "HEK293T; empty vector control", "HEK293T; WT"]
    # The same values in every group, so each violin spans the plot's middle.
    data = pd.DataFrame(
        {"genotype": groups * 5, "TPM": [10.0 + i for i in range(5) for _ in groups]}
    )
    fig = plot_tpm_violin_plotly(data, group_col="genotype", group_order=groups)
    app = Dash(__name__, assets_folder=str(ASSETS_DIR))
    app.layout = html.Div(
        html.Div(dcc.Graph(id="expression-plot", figure=fig), id="plot-container"),
        style={"width": "176px"},
    )
    dash_duo.start_server(app)
    dash_duo.wait_for_element("#expression-plot .violinlayer path")
    # plot_reflow.js redraws in the narrow layout, which hides the tooltip.
    until(
        lambda: dash_duo.driver.execute_script(
            "const plot = document.querySelector('#expression-plot .js-plotly-plot');"
            "return plot.layout.meta === 'reflow-narrow' && !plot._reflowBusy;"
        ),
        timeout=10,
    )

    def tooltip_text(selector="#expression-plot .nsewdrag"):
        # The middle of the plot area is the second group's violin.
        target = dash_duo.find_element(selector)
        ActionChains(dash_duo.driver).move_to_element(target).move_by_offset(
            1, 1
        ).perform()
        return dash_duo.driver.execute_script(
            "const tip = document.getElementById('plot-tooltip');"
            "return tip && !tip.hidden ? tip.innerText : '';"
        )

    until(tooltip_text, timeout=10)
    lines = tooltip_text().splitlines()
    # The axis shows numbers at this width, so the name keeps its number.
    assert lines[0] == "2. HEK293T; empty vector control (n=5)"
    assert lines[1] == "log10(TPM + 1.0)"
    # TPM 10 to 14 in each group: log10(15), log10(13) and log10(11).
    assert "Max: 1.1761" in lines
    # Plotly's own method would give Q3 1.1557 and Q1 1.0702.
    assert "Q3: 1.1461" in lines
    assert "Median: 1.1139" in lines
    assert "Q1: 1.0792" in lines
    assert "Min: 1.0414" in lines
    fits, plotly_label = dash_duo.driver.execute_script("""
        const tip = document.getElementById('plot-tooltip');
        const box = tip.getBoundingClientRect();
        return [
            box.left >= 0 && box.top >= 0 && box.right <= window.innerWidth &&
                box.bottom <= window.innerHeight &&
                tip.scrollWidth <= tip.clientWidth,
            getComputedStyle(document.querySelector('.hoverlayer')).display,
        ];
        """)
    assert fits, "The tooltip runs past the window's edges"
    assert plotly_label == "none"

    # The first point drawn is the first sample of group 1: log10(10 + 1).
    until(lambda: "Median" not in tooltip_text(FIRST_POINT), timeout=10)
    assert tooltip_text(FIRST_POINT).splitlines() == [
        "1. BICC1_KO; HEK293T (n=5)",
        "log10(TPM + 1.0): 1.0414",
    ]
