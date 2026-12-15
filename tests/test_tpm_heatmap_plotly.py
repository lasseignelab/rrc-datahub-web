"""Tests for components/tpm_heatmap_plotly.py: the multi-gene heatmap."""

import colorsys
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.colors as pc
import pytest
from dash import Dash, dcc, html
from dash.testing.wait import until
from selenium.webdriver.common.action_chains import ActionChains
from selenium.webdriver.common.keys import Keys

from components.tpm_heatmap_plotly import (
    ANNOTATION_COLORS,
    MISSING_COLOR,
    SEX_PALETTE,
    build_expression_matrix,
    constant_genes,
    discrete_colorscale,
    encode_track,
    gene_stats,
    informative_annotations,
    join_and,
    min_attainable_p,
    order_columns,
    ordered_palette,
    plot_tpm_heatmap_plotly,
    sample_annotations,
    scale_rows,
    significance_stars,
)
from components.tpm_violin_plot_plotly import DEFAULT_COLORS

ASSETS_DIR = Path(__file__).resolve().parent.parent / "assets"


def _make_data(n_per_group=4, genes=("Pkd1", "Pkd2", "Lcn2")):
    """Build long TPM data: WT and KO samples, with Lcn2 up in KO."""
    rows = []
    for g_index, group in enumerate(["WT", "KO"]):
        for i in range(n_per_group):
            run = f"SRR{g_index}{i}"
            for gene_index, gene in enumerate(genes):
                tpm = 10.0 * (gene_index + 1) + i
                if gene == "Lcn2" and group == "KO":
                    tpm *= 8
                rows.append(
                    {
                        "run": run,
                        "gene": gene,
                        "TPM": tpm,
                        "genotype": group,
                        "sex": "F" if i % 2 else "M",
                    }
                )
    return pd.DataFrame(rows)


def _is_blue_or_red(color):
    """True if a colour's hue is blue or red (ignoring greys and near-black)."""
    if color.startswith("#"):
        rgb = pc.hex_to_rgb(color)
    else:
        rgb = pc.unlabel_rgb(color)
    hue, _, saturation = colorsys.rgb_to_hls(*(c / 255 for c in rgb))
    if saturation < 0.2:
        return False
    degrees = hue * 360
    return degrees < 20 or degrees > 330 or 180 < degrees < 270


def _heatmaps(fig):
    """Return the heatmap traces: annotation tracks first, main last."""
    return [t for t in fig.data if t.type == "heatmap"]


# --- build_expression_matrix -------------------------------------------------


def test_matrix_is_genes_by_samples_log2():
    """The pivot puts genes on rows, samples on columns, log2(TPM + 1)."""
    data = pd.DataFrame(
        {"run": ["S1", "S2"], "gene": ["Pkd1", "Pkd1"], "TPM": [0.0, 3.0]}
    )
    matrix = build_expression_matrix(data)
    assert list(matrix.index) == ["Pkd1"]
    assert list(matrix.columns) == ["S1", "S2"]
    assert matrix.loc["Pkd1"].tolist() == [0.0, 2.0]


def test_matrix_follows_gene_order_and_skips_absent_genes():
    """Rows follow the requested order; genes not in the data are skipped."""
    matrix = build_expression_matrix(_make_data(), gene_order=["Lcn2", "Nope", "Pkd1"])
    assert list(matrix.index) == ["Lcn2", "Pkd1"]


def test_matrix_rejects_gene_order_with_no_matches():
    """A gene order that matches nothing is an error, not an empty plot."""
    with pytest.raises(ValueError, match="None of the requested genes"):
        build_expression_matrix(_make_data(), gene_order=["Nope"])


def test_matrix_rejects_duplicate_sample_gene_rows():
    """Two TPM values for one sample and gene cannot be pivoted."""
    data = _make_data()
    with pytest.raises(ValueError, match="one TPM value per gene"):
        build_expression_matrix(pd.concat([data, data.iloc[[0]]]))


def test_missing_gene_for_a_sample_stays_nan():
    """A gene absent for one sample is NaN, not silently zero."""
    data = _make_data().query("not (run == 'SRR00' and gene == 'Pkd1')")
    matrix = build_expression_matrix(data)
    assert np.isnan(matrix.loc["Pkd1", "SRR00"])


# --- scale_rows / constant_genes ---------------------------------------------


def test_zscore_rows_have_mean_zero_and_sd_one():
    """Each gene is centred and scaled with the sample SD, like R's scale()."""
    scaled = scale_rows(build_expression_matrix(_make_data()))
    assert np.allclose(scaled.mean(axis=1), 0)
    assert np.allclose(scaled.std(axis=1, ddof=1), 1)


def test_zscore_constant_gene_is_nan_and_listed():
    """A gene with no variation is blank rather than divided by zero."""
    data = _make_data()
    data.loc[data.gene == "Pkd2", "TPM"] = 5.0
    matrix = build_expression_matrix(data)
    assert scale_rows(matrix).loc["Pkd2"].isna().all()
    assert constant_genes(matrix) == ["Pkd2"]


# --- sample annotations ------------------------------------------------------


def test_sample_annotations_fill_missing_values():
    """Empty and null metadata become "Not provided"."""
    data = _make_data()
    data.loc[data.run == "SRR00", "sex"] = None
    data.loc[data.run == "SRR01", "sex"] = ""
    meta = sample_annotations(data, "run", ["sex"])
    assert meta.loc["SRR00", "sex"] == "Not provided"
    assert meta.loc["SRR01", "sex"] == "Not provided"


def test_sample_annotations_reject_conflicting_values():
    """One sample with two sexes means the input was joined wrongly."""
    data = _make_data()
    data.loc[(data.run == "SRR00") & (data.gene == "Pkd1"), "sex"] = "F"
    data.loc[(data.run == "SRR00") & (data.gene == "Pkd2"), "sex"] = "M"
    with pytest.raises(ValueError, match="one value per annotation"):
        sample_annotations(data, "run", ["sex"])


# --- column ordering ---------------------------------------------------------


def test_split_keeps_groups_contiguous_in_requested_order():
    """Split blocks follow split_order and hold only their own group."""
    data = _make_data()
    matrix = scale_rows(build_expression_matrix(data))
    meta = sample_annotations(data, "run", ["genotype"])
    blocks = order_columns(matrix, meta, "genotype", ["KO", "WT"], cluster=True)
    assert [meta.loc[b, "genotype"].unique().tolist() for b in blocks] == [
        ["KO"],
        ["WT"],
    ]
    assert sorted(s for b in blocks for s in b) == sorted(matrix.columns)


def test_split_appends_levels_missing_from_split_order():
    """No sample is dropped when split_order leaves a level out."""
    data = _make_data()
    matrix = build_expression_matrix(data)
    meta = sample_annotations(data, "run", ["genotype"])
    blocks = order_columns(matrix, meta, "genotype", ["KO"], cluster=False)
    assert len(blocks) == 2
    assert sum(len(b) for b in blocks) == len(matrix.columns)


# --- annotation colours ------------------------------------------------------


def test_encode_track_puts_missing_last_and_grey():
    """Missing labels sort last and take the missing colour."""
    codes, categories, colors = encode_track(["M", "Not provided", "F", "M"])
    assert categories == ["F", "M", "Not provided"]
    assert codes == [1, 2, 0, 1]
    assert colors[-1] == MISSING_COLOR


def test_encode_track_uses_palette_order_and_colors():
    """A palette sets both the category order and the colours."""
    palette = {"WT": "#111111", "KO": "#222222"}
    _, categories, colors = encode_track(["KO", "WT"], palette)
    assert categories == ["WT", "KO"]
    assert colors == ["#111111", "#222222"]


def test_split_track_legend_follows_split_order():
    """The group legend lists groups in the same order as the blocks."""
    fig = plot_tpm_heatmap_plotly(
        _make_data(), split_col="genotype", split_order=["WT", "KO"]
    )
    names = [t.name for t in fig.data if t.type == "scatter"]
    assert names == ["WT", "KO"]


def test_group_track_uses_violin_palette():
    """A violin-style group palette colours the group track unchanged."""
    palette = {
        g: DEFAULT_COLORS[i % len(DEFAULT_COLORS)] for i, g in enumerate(["KO", "WT"])
    }
    fig = plot_tpm_heatmap_plotly(
        _make_data(),
        annotation_palettes={"genotype": palette},
        split_col="genotype",
        split_order=["WT", "KO"],
    )
    legend = {t.name: t.marker.color for t in fig.data if t.type == "scatter"}
    assert legend == palette


def test_encode_track_offset_avoids_reusing_colors():
    """Separate tracks get different default colours via the offset."""
    _, _, first = encode_track(["F", "M"])
    _, _, second = encode_track(["Kidney"], color_offset=2)
    assert second[0] not in first


def test_sex_palette_keeps_missing_grey():
    """The sex palette colours both sexes; missing sex stays grey."""
    _, categories, colors = encode_track(
        ["male", "Not provided", "female"], SEX_PALETTE
    )
    assert categories == ["female", "male", "Not provided"]
    assert colors == [SEX_PALETTE["female"], SEX_PALETTE["male"], MISSING_COLOR]


def test_track_colors_avoid_blue_and_red():
    """Default, sex and age colours stay off the z-score's blue-red scale.

    Group colours are exempt: they come from the violin plot's palette.
    """
    age = ordered_palette(["1 month", "3 months", "6 months", "Not provided"])
    colors = [*ANNOTATION_COLORS, *SEX_PALETTE.values(), *age.values()]
    assert not [c for c in colors if _is_blue_or_red(c)]


@pytest.mark.parametrize("n_colors", [1, 2, 5])
def test_discrete_colorscale_has_one_band_per_color(n_colors):
    """Each colour fills one band, and the scale spans 0 to 1."""
    colors = [f"#00000{i}" for i in range(n_colors)]
    scale = discrete_colorscale(colors)
    assert scale[0][0] == 0.0 and scale[-1][0] == 1.0
    assert {c for _, c in scale} == set(colors)


def test_ordered_palette_greys_missing_and_shades_the_rest():
    """Ordered categories get distinct shades; missing stays grey."""
    palette = ordered_palette(["1 month", "3 months", "Not provided"])
    assert palette["Not provided"] == MISSING_COLOR
    assert palette["1 month"] != palette["3 months"]


# --- full figure -------------------------------------------------------------


def test_figure_has_one_track_per_annotation_plus_main():
    """Two annotation columns give two track heatmaps and one main heatmap."""
    fig = plot_tpm_heatmap_plotly(_make_data(), annotation_cols=["genotype", "sex"])
    heatmaps = _heatmaps(fig)
    assert len(heatmaps) == 3
    assert np.asarray(heatmaps[-1].z).shape == (3, 8)


def test_legend_lists_every_category_under_its_track():
    """Every category appears in the legend, grouped by its track label."""
    fig = plot_tpm_heatmap_plotly(
        _make_data(),
        annotation_cols=["genotype", "sex"],
        annotation_labels={"genotype": "Group", "sex": "Sex"},
    )
    entries = {
        (t.legendgrouptitle.text, t.name) for t in fig.data if t.type == "scatter"
    }
    assert entries == {("Group", "KO"), ("Group", "WT"), ("Sex", "F"), ("Sex", "M")}


def test_colorbar_and_legends_are_centred_rows_under_heatmap():
    """The z-score bar is centred under the plot; the legends centred below.

    The page script joins them into one row when they fit; the figure
    itself must not overlap them.
    """
    fig = _stats_fig()
    bar = _heatmaps(fig)[-1].colorbar
    legend = fig.layout.legend
    assert bar.orientation == "h"
    assert (bar.x, bar.xanchor, bar.yanchor) == (0.5, "center", "top")
    assert bar.title.text == "Row z-score" and bar.title.side == "top"
    assert bar.y < 0
    assert (legend.x, legend.xanchor, legend.yanchor) == (0.5, "center", "top")
    assert legend.y < bar.y
    # A fixed pixel length keeps the bar drawable when the plot is narrow.
    assert (bar.lenmode, bar.len) == ("pixels", 180)


def test_split_draws_a_gap_between_groups():
    """Two split groups give one white gap line."""
    fig = plot_tpm_heatmap_plotly(_make_data(), split_col="genotype")
    assert len(fig.layout.shapes) == 1
    assert fig.layout.shapes[0].x0 == 3.5


def test_gene_order_is_kept_when_given():
    """A caller's gene order wins over row clustering."""
    order = ["Pkd2", "Lcn2", "Pkd1"]
    fig = plot_tpm_heatmap_plotly(_make_data(), gene_order=order)
    assert list(_heatmaps(fig)[-1].y) == order


def test_log_scale_shows_log2_values():
    """scale='log' plots log2(TPM + 1) without z-scoring."""
    fig = plot_tpm_heatmap_plotly(
        _make_data(), scale="log", gene_order=["Pkd1"], cluster_columns=False
    )
    main = _heatmaps(fig)[-1]
    assert np.isclose(main.z[0][0], np.log2(10.0 + 1))
    assert main.colorbar.title.text == "log2(TPM + 1)"


def test_height_grows_with_gene_count():
    """More genes give a taller figure so rows stay readable."""
    genes = [f"G{i}" for i in range(30)]
    small = plot_tpm_heatmap_plotly(_make_data())
    large = plot_tpm_heatmap_plotly(_make_data(genes=genes))
    assert large.layout.height > small.layout.height


def test_title_carries_dataset_accession():
    """The subtitle line names the dataset, like the violin plot."""
    fig = plot_tpm_heatmap_plotly(
        _make_data(), title="3 genes", dataset_accession="PRJNA123"
    )
    assert fig.layout.title.text == "3 genes<br><sup>Dataset PRJNA123</sup>"


def test_hover_names_gene_sample_tpm_and_metadata():
    """Main heatmap hover shows the gene, sample, TPM and annotations."""
    fig = plot_tpm_heatmap_plotly(
        _make_data(),
        annotation_cols=["sex"],
        annotation_labels={"sex": "Sex"},
        gene_order=["Pkd1"],
        cluster_columns=False,
    )
    text = _heatmaps(fig)[-1].text[0][0]
    assert "Gene: <i>Pkd1</i>" in text
    assert "Sample: SRR00" in text
    assert "TPM: 10.00" in text
    assert "Sex: M" in text


@pytest.mark.parametrize(
    "kwargs, message",
    [
        ({"scale": "raw"}, "Unknown scale"),
        ({"annotation_cols": ["age"]}, "Missing column"),
    ],
)
def test_bad_arguments_raise_clear_errors(kwargs, message):
    """Bad options fail with a message that names the problem."""
    with pytest.raises(ValueError, match=message):
        plot_tpm_heatmap_plotly(_make_data(), **kwargs)


# --- statistics ---------------------------------------------------------------


def _stats_fig(n_per_group=6, **kwargs):
    """Build a figure with stars for the genotype column."""
    return plot_tpm_heatmap_plotly(
        _make_data(n_per_group=n_per_group),
        annotation_cols=["genotype", "sex"],
        annotation_labels={"genotype": "Group", "sex": "Sex"},
        stats_col="genotype",
        **kwargs,
    )


def _star_texts(fig):
    """Return {gene: stars} for the star annotations (not the header)."""
    return {a.y: a.text for a in fig.layout.annotations if a.yref != "paper"}


def test_gene_stats_matches_violin_test_and_bh():
    """Raw p-values match the violin test; adjusted ones are BH."""
    data = _make_data(n_per_group=6)
    table = gene_stats(data, "gene", "TPM", "genotype")
    assert set(table["test"]) == {"Mann-Whitney U"}
    lcn2 = data[data.gene == "Lcn2"]
    from scipy import stats as sps

    expected = sps.mannwhitneyu(
        lcn2[lcn2.genotype == "KO"].TPM,
        lcn2[lcn2.genotype == "WT"].TPM,
        alternative="two-sided",
    ).pvalue
    assert np.isclose(table.loc["Lcn2", "p_value"], expected)
    ranked = table["p_value"].sort_values()
    m = len(ranked)
    bh = (ranked * m / np.arange(1, m + 1))[::-1].cummin()[::-1].clip(upper=1)
    assert np.allclose(table.loc[bh.index, "p_adjusted"], bh)


def test_gene_stats_three_groups_use_kruskal_wallis():
    """Three groups get the omnibus Kruskal-Wallis test."""
    data = _make_data()
    data.loc[data.run.isin(["SRR10", "SRR11"]), "genotype"] = "HET"
    table = gene_stats(data, "gene", "TPM", "genotype")
    assert set(table["test"]) == {"Kruskal-Wallis"}


def test_gene_stats_uncomputable_gene_is_left_out_of_adjustment():
    """A gene with no variation is not tested and not counted by BH."""
    data = _make_data(n_per_group=6)
    data.loc[data.gene == "Pkd2", "TPM"] = 5.0
    table = gene_stats(data, "gene", "TPM", "genotype")
    assert np.isnan(table.loc["Pkd2", "p_adjusted"])
    assert table.loc["Pkd2", "stars"] == ""
    # BH over the two tested genes only: the smaller p is doubled.
    assert np.isclose(table.loc["Lcn2", "p_adjusted"], table.loc["Lcn2", "p_value"] * 2)


@pytest.mark.parametrize(
    "p_adjusted, expected",
    [(0.0005, "***"), (0.005, "**"), (0.03, "*"), (0.05, ""), (np.nan, "")],
)
def test_significance_stars_thresholds(p_adjusted, expected):
    """Stars follow the usual 0.05 / 0.01 / 0.001 cut-offs."""
    assert significance_stars(p_adjusted) == expected


@pytest.mark.parametrize(
    "sizes, expected",
    [([3, 3], 0.1), ([4, 4], 2 / 70), ([2, 2, 2], None)],
)
def test_min_attainable_p(sizes, expected):
    """3 vs 3 can never beat p = 0.1; 3+ groups get no floor."""
    result = min_attainable_p(sizes)
    if expected is None:
        assert result is None
    else:
        assert result is not None and np.isclose(result, expected)


@pytest.mark.parametrize(
    "items, expected",
    [
        ([], ""),
        (["A"], "A"),
        (["A", "B"], "A and B"),
        (["A", "B", "C"], "A, B, and C"),
    ],
)
def test_join_and_uses_serial_comma(items, expected):
    """Three or more items get a comma before "and"; two do not."""
    assert join_and(items) == expected


def test_stars_mark_only_the_different_gene():
    """Only Lcn2 differs between groups, so only Lcn2 gets stars."""
    stars = _star_texts(_stats_fig())
    assert stars == {"Lcn2": "**"}


def test_subtitle_says_what_was_tested():
    """The subtitle names the tested variable, test and adjustment."""
    title = _stats_fig().layout.title.text
    # One short line per piece, so the title fits mid-width screens.
    assert title == (
        "<sup>Statistics (stars): Group differences only (Sex not tested)</sup>"
        "<br><sup>Mann-Whitney U, BH-adjusted across 3 genes</sup>"
    )


def test_star_legend_names_tested_variable_and_cutoffs():
    """The stars are explained in a "Statistics: Group only" legend group."""
    fig = _stats_fig()
    entries = [t for t in fig.data if t.legendgroup == "stats"]
    assert {t.legendgrouptitle.text for t in entries} == {"Statistics: Group only"}
    assert [t.name for t in entries] == [
        "*  adj. p < 0.05",
        "**  adj. p < 0.01",
        "***  adj. p < 0.001",
    ]
    assert {t.marker.color for t in entries} == {"rgba(0,0,0,0)"}


def test_no_column_title_above_stars():
    """Only the stars themselves are annotations; there is no header."""
    assert all(a.yref != "paper" for a in _stats_fig().layout.annotations)


def test_track_legends_exclude_stats_entries():
    """Track legends are unchanged by adding the stats legend group."""
    fig = _stats_fig()
    groups = [t.legendgroup for t in fig.data if t.type == "scatter"]
    assert groups.count("stats") == 3
    assert set(groups) == {"genotype", "sex", "stats"}


def test_small_groups_warn_that_stars_are_impossible():
    """3 vs 3 cannot reach p < 0.05, and the subtitle says so."""
    fig = _stats_fig(n_per_group=3)
    assert "Too few samples per group to reach p < 0.05" in fig.layout.title.text
    assert not _star_texts(fig)


def test_hover_carries_gene_test_result():
    """Every cell of a gene shows that gene's test and adjusted p."""
    fig = _stats_fig(gene_order=["Lcn2"], cluster_columns=False)
    text = _heatmaps(fig)[-1].text[0][0]
    assert "Group test: Mann-Whitney U, p=" in text
    assert "BH-adjusted p=" in text


def test_subtitle_names_every_untested_track():
    """With sex and age tracks, both are named as not tested."""
    data = _make_data(n_per_group=6)
    data["age"] = "1 month"
    fig = plot_tpm_heatmap_plotly(
        data,
        annotation_cols=["genotype", "sex", "age"],
        annotation_labels={"genotype": "Group", "sex": "Sex", "age": "Age"},
        stats_col="genotype",
    )
    assert "Group differences only (Sex and Age not tested)" in fig.layout.title.text


def test_top_margin_grows_with_subtitle_lines():
    """Each extra subtitle line adds top margin, so the title never overlaps."""
    plain = plot_tpm_heatmap_plotly(_make_data(), dataset_accession="PRJNA1")
    stats = plot_tpm_heatmap_plotly(
        _make_data(n_per_group=6), dataset_accession="PRJNA1", stats_col="genotype"
    )
    assert stats.layout.margin.t > plain.layout.margin.t
    # Title pinned to the top edge in px.
    assert (stats.layout.title.yanchor, stats.layout.title.pad.t) == ("top", 30)


def test_no_stats_without_stats_col():
    """Without stats_col there are no stars and no stats subtitle."""
    fig = plot_tpm_heatmap_plotly(_make_data(n_per_group=6))
    assert not fig.layout.annotations
    assert "Stars" not in (fig.layout.title.text or "")


# --- tracks with no information ----------------------------------------------


def _no_sex_data():
    """Data where sex is "Not provided" for every sample."""
    data = _make_data(n_per_group=6)
    data["sex"] = "Not provided"
    return data


def test_all_missing_track_is_dropped():
    """A track that is missing for every sample is not drawn or listed."""
    fig = plot_tpm_heatmap_plotly(
        _no_sex_data(),
        annotation_cols=["genotype", "sex"],
        annotation_labels={"genotype": "Group", "sex": "Sex"},
    )
    assert len(_heatmaps(fig)) == 2  # group track and main heatmap
    groups = {t.legendgroup for t in fig.data if t.type == "scatter"}
    assert groups == {"genotype"}


def test_partly_missing_track_is_kept():
    """Some missing values still leave the track, with those samples grey."""
    data = _make_data(n_per_group=6)
    data.loc[data.run == "SRR00", "sex"] = "Not provided"
    fig = plot_tpm_heatmap_plotly(data, annotation_cols=["genotype", "sex"])
    assert len(_heatmaps(fig)) == 3


def test_dropped_track_not_named_as_untested():
    """The subtitle names only tracks that are shown as not tested."""
    data = _no_sex_data()
    data["age"] = "1 month"
    fig = plot_tpm_heatmap_plotly(
        data,
        annotation_cols=["genotype", "sex", "age"],
        annotation_labels={"genotype": "Group", "sex": "Sex", "age": "Age"},
        stats_col="genotype",
    )
    assert "Group differences only (Age not tested)" in fig.layout.title.text


def test_split_and_stats_columns_are_always_kept():
    """Group stays even if it were all missing, since it splits the plot."""
    data = _make_data()
    data["genotype"] = "Not provided"
    meta = sample_annotations(data, "run", ["genotype", "sex"])
    assert informative_annotations(meta, ["genotype", "sex"], keep=["genotype"]) == [
        "genotype",
        "sex",
    ]


def test_dropping_can_be_turned_off():
    """drop_missing_annotations=False keeps an all-missing track."""
    fig = plot_tpm_heatmap_plotly(
        _no_sex_data(),
        annotation_cols=["genotype", "sex"],
        drop_missing_annotations=False,
    )
    assert len(_heatmaps(fig)) == 3


# --- Hover tooltip (assets/heatmap_tooltip.js) -------------------------------


def test_hover_tooltip_is_not_cut_off_on_a_narrow_plot(dash_duo):
    """On a plot as narrow as at 400% zoom, the whole hover text is readable.

    Plotly's own label does not wrap, so the plot's edges cut it off. Uses a
    small app with the real assets, since CI has no database to draw from.
    """
    fig = plot_tpm_heatmap_plotly(
        _make_data(), annotation_cols=["genotype", "sex"], stats_col="genotype"
    )
    app = Dash(__name__, assets_folder=str(ASSETS_DIR))
    app.layout = html.Div(
        html.Div(
            dcc.Graph(
                id="expression-plot",
                figure=fig,
                style={"height": f"{fig.layout.height}px"},
            ),
            id="plot-container",
            className="plot-heatmap",
        ),
        style={"width": "176px"},
    )
    dash_duo.start_server(app)
    dash_duo.wait_for_element("#expression-plot .heatmaplayer image")
    # plot_reflow.js redraws in the narrow layout, which hides the tooltip.
    until(
        lambda: dash_duo.driver.execute_script(
            "const plot = document.querySelector('#expression-plot .js-plotly-plot');"
            "return plot.layout.meta === 'reflow-narrow' && !plot._reflowBusy;"
        ),
        timeout=10,
    )

    def tooltip_text():
        # The last drag layer covers the main heatmap.
        cells = dash_duo.find_elements("#expression-plot .nsewdrag")[-1]
        ActionChains(dash_duo.driver).move_to_element(cells).move_by_offset(
            3, 3
        ).perform()
        return dash_duo.driver.execute_script(
            "const tip = document.getElementById('heatmap-tooltip');"
            "return tip && !tip.hidden ? tip.innerText : '';"
        )

    until(tooltip_text, timeout=10)
    lines = tooltip_text().splitlines()
    assert lines[0].startswith("Gene: ")
    assert lines[1].startswith("Sample: SRR")
    assert "BH-adjusted p=" in lines[-1]
    fits, plotly_label = dash_duo.driver.execute_script("""
        const tip = document.getElementById('heatmap-tooltip');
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

    ActionChains(dash_duo.driver).send_keys(Keys.ESCAPE).perform()
    assert dash_duo.driver.execute_script(
        "return document.getElementById('heatmap-tooltip').hidden;"
    )
