"""Tests for components/tpm_violin_plot_plotly.py: automatic stats tests."""

import pandas as pd
import pytest

from components.tpm_violin_plot_plotly import (
    plot_tpm_violin_plotly,
    select_stat_test,
    stat_result,
)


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
