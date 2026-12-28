"""Tests for the Analysis page's chat-link handling (pages/analysis.py)."""

import math
from types import SimpleNamespace

import pandas as pd
import pytest
from dash import no_update
from sqlalchemy import create_engine, text
from sqlalchemy.dialects.postgresql import NUMRANGE
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import app  # registers pages before pages.analysis is imported
from components.chat_assistant import build_analysis_link
from db.models import Base, Dataset, Gene, Run, Sample, SampleGene
from pages import analysis


def test_parse_url_filters_round_trips_chat_links():
    """A link built by the chat assistant parses back to the same settings."""
    url = build_analysis_link(
        ["prjna2", "PRJNA1", "PRJNA2"],
        genes=["Pkd1", "Pkd2"],
        scientific_name=["Mus musculus"],
        sex=["female"],
        sample_type=["kidney (whole)"],
        min_age_days=30,
        max_age_days=182.5,
    )
    parsed = analysis._parse_url_filters(url.split("?", 1)[1])
    assert analysis._url_gene_candidates(url.split("?", 1)[1]) == ["Pkd1", "Pkd2"]
    assert parsed["datasets"] == ["PRJNA2", "PRJNA1"]
    assert parsed["scientific_name"] == ["Mus musculus"]
    assert parsed["sex"] == ["female"]
    assert parsed["underlying_variant"] == []
    assert parsed["sample_type"] == ["kidney (whole)"]
    assert parsed["min_age_days"] == 30
    assert parsed["max_age_days"] == 182.5


def test_parse_url_filters_ignores_missing_and_malformed_values():
    """Absent or non-numeric parameters come back empty, never raise."""
    parsed = analysis._parse_url_filters("?gene=Pkd1&min_age_days=abc&max_age_days=inf")
    assert parsed["datasets"] == []
    assert parsed["sex"] == []
    assert parsed["min_age_days"] is None
    assert parsed["max_age_days"] is None
    assert analysis._parse_url_filters(None)["datasets"] == []


def test_hand_written_link_parameter_names_are_accepted():
    """?genes= and ?dataset= work like ?gene= and ?datasets=.

    The chat model sometimes writes the link itself and uses the
    analysis_link tool's argument name, e.g. ?genes=GLIS2.
    """
    query = "?genes=GLIS2&dataset=prjna1225177"
    assert analysis._url_gene_candidates(query) == ["GLIS2"]
    assert analysis._parse_url_filters(query)["datasets"] == ["PRJNA1225177"]
    # Both names together: ?gene= first, duplicates kept once.
    both = "?gene=Pkd1&genes=Pkd2,pkd1&datasets=PRJNA1&dataset=PRJNA2,prjna1"
    assert analysis._url_gene_candidates(both) == ["Pkd1", "Pkd2"]
    assert analysis._parse_url_filters(both)["datasets"] == ["PRJNA1", "PRJNA2"]


def test_match_options_is_case_insensitive_and_keeps_db_spelling():
    """Requested values match dropdown options ignoring case."""
    matched = analysis._match_options(["FEMALE", "other"], ["female", "male"])
    assert matched == ["female"]


def test_limit_rows_keeps_only_answer_datasets():
    """With a limit, only the answer's datasets stay in the table."""
    rows = [{"bioproject": "PRJNA1"}, {"bioproject": "PRJNA2"}]
    assert analysis._limit_rows(rows, ["PRJNA2"]) == [{"bioproject": "PRJNA2"}]
    assert analysis._limit_rows(rows, None) == rows


def test_choose_selected_prefers_first_answer_dataset_when_limit_set():
    """A new chat link selects the answer's first dataset that is listed."""
    listed = ["PRJNA1", "PRJNA2", "PRJNA3"]
    limit = ["PRJNA9", "PRJNA3", "PRJNA1"]
    assert analysis._choose_selected(listed, "PRJNA1", limit, True) == "PRJNA3"
    # Later filter changes keep the user's choice while it is still listed.
    assert analysis._choose_selected(listed, "PRJNA1", limit, False) == "PRJNA1"
    assert analysis._choose_selected(listed, "PRJNA2", None, False) == "PRJNA2"
    assert analysis._choose_selected(listed, "PRJNA7", None, False) == "PRJNA1"
    assert analysis._choose_selected([], "PRJNA1", limit, True) is None


def test_apply_url_filters_sets_only_named_filters(monkeypatch):
    """Named filters are set (and their 'not provided' box unticked);
    unnamed or unmatched ones are left alone."""
    monkeypatch.setattr(analysis, "_all_sexes", ["female", "male"])
    monkeypatch.setattr(analysis, "_all_scientific_names", ["Mus musculus"])
    result = analysis.apply_url_filters(
        "?datasets=PRJNA1&sex=Female&scientific_name=Danio+rerio&max_age_days=60"
    )
    (
        names,
        sexes,
        unknown_sex,
        variants,
        unknown_variant,
        wildtype_only,
        sample_types,
        age_min,
        age_max,
        unknown_age,
        limit,
    ) = result
    assert sexes == ["female"]
    assert unknown_sex == []
    # No species matched, so that filter keeps its default.
    assert names is no_update
    assert variants is no_update and unknown_variant is no_update
    assert wildtype_only is no_update
    assert sample_types is no_update
    assert age_min is no_update
    assert age_max == 60
    assert unknown_age == []
    assert limit == ["PRJNA1"]


def test_apply_url_filters_without_params_changes_nothing():
    """A plain /analysis visit leaves every filter at its default."""
    result = analysis.apply_url_filters("")
    assert all(value is no_update for value in result[:-1])
    assert result[-1] is None


@pytest.fixture(name="variant_session")
def fixture_variant_session(monkeypatch):
    """Point the page at an in-memory sample table with one dataset of each
    kind: 1 Pkd1 + wild-type, 2 wild-type only, 3 Not provided,
    4 wild-type + blank, 5 Pkd2 only."""
    engine = create_engine("sqlite://", poolclass=StaticPool)
    samples = [
        (1, "Pkd1"),
        (1, "wild-type"),
        (2, "wild-type"),
        (2, "wild-type"),
        (3, "Not provided"),
        (4, "wild-type"),
        (4, None),
        (5, "Pkd2"),
    ]
    with engine.begin() as conn:
        conn.execute(
            text(
                "CREATE TABLE sample (id INTEGER PRIMARY KEY,"
                " dataset_id INTEGER, underlying_variant TEXT)"
            )
        )
        conn.execute(
            text(
                "INSERT INTO sample (dataset_id, underlying_variant)"
                " VALUES (:dataset, :variant)"
            ),
            [{"dataset": d, "variant": v} for d, v in samples],
        )
    session_factory = sessionmaker(bind=engine)
    monkeypatch.setattr(analysis, "SessionLocal", session_factory)
    with session_factory() as session:
        yield session
    engine.dispose()


def _datasets_matching(session, variants, include_unknown, include_wildtype_only):
    """Return the dataset ids the underlying-variant filter keeps."""
    condition = analysis._variant_condition(
        variants, include_unknown, include_wildtype_only
    )
    return {i for (i,) in session.query(Sample.dataset_id).filter(condition)}


def test_default_variant_filter_keeps_every_dataset(variant_session):
    """With nothing deselected, a wild-type-only dataset is listed too (#89)."""
    variants = analysis._get_all_underlying_variants()
    assert variants == ["Pkd1", "Pkd2"]  # wild-type is not a variant
    assert _datasets_matching(variant_session, variants, True, True) == {1, 2, 3, 4, 5}


@pytest.mark.parametrize(
    ("variants", "include_unknown", "include_wildtype_only", "expected"),
    [
        ([], False, True, {2}),
        (["Pkd1"], False, False, {1}),
        (["Pkd1"], False, True, {1, 2}),
        ([], True, False, {3, 4}),
        (["Pkd1", "Pkd2"], True, False, {1, 3, 4, 5}),
    ],
)
def test_variant_filter_separates_wildtype_only_datasets(
    variant_session, variants, include_unknown, include_wildtype_only, expected
):
    """Wild-type controls alone never make a dataset match a variant filter."""
    matching = _datasets_matching(
        variant_session, variants, include_unknown, include_wildtype_only
    )
    assert matching == expected


def test_wildtype_only_box_works_without_any_variant(monkeypatch):
    """Clearing the variants still queries while the wild-type box is ticked."""
    monkeypatch.setattr(
        analysis, "_get_dataset_table", lambda *_args: [{"bioproject": "PRJNA1"}]
    )
    monkeypatch.setattr(analysis, "_build_table_rows", lambda *_args: ["row"])
    monkeypatch.setattr(analysis, "ctx", SimpleNamespace(triggered_prop_ids={}))

    def count(wildtype_only):
        return analysis.filter_datasets(
            ["Homo sapiens"],
            [],
            [],
            wildtype_only,
            [],
            ["organoid"],
            [],
            ["include"],
            [0, 365],
            ["include"],
            None,
            None,
        )[2]

    assert count(["include"]) == "1 dataset"
    assert count([]) == "0 datasets"


def test_chat_link_variant_unticks_both_include_boxes(monkeypatch):
    """A link for a variant shows only datasets with that variant; a link for
    wild-type samples, which no option matches, keeps the defaults."""
    monkeypatch.setattr(analysis, "_all_underlying_variants", ["Pkd1", "Pkd2"])
    result = analysis.apply_url_filters("?underlying_variant=pkd1")
    assert result[3:6] == (["Pkd1"], [], [])
    result = analysis.apply_url_filters("?underlying_variant=wild-type")
    assert all(value is no_update for value in result[3:6])


def _caption_data():
    """Two groups with clearly different TPM values."""
    return pd.DataFrame(
        {
            "genotype": ["WT"] * 5 + ["KO"] * 5,
            "TPM": [1, 2, 3, 4, 5, 20, 21, 22, 23, 24],
        }
    )


def test_plot_caption_describes_plot_without_stats():
    """Caption names the gene, group count and groups."""
    caption = analysis._plot_caption("Pkd2", ["KO", "WT"], _caption_data(), False)
    assert caption == (
        'Violin plot of log₁₀(TPM + 1) for Pkd2 across 2 groups: "KO", "WT".'
    )


def test_plot_caption_includes_stats_result():
    """With stats on, the caption carries the same test and p-value as the title."""
    caption = analysis._plot_caption("Pkd2", ["KO", "WT"], _caption_data(), True)
    assert caption.endswith('"KO", "WT". Mann-Whitney U, p=0.00794.')


def test_plot_caption_single_group_wording():
    """One group uses the singular and explains why no test ran."""
    data = _caption_data().query("genotype == 'WT'")
    caption = analysis._plot_caption("Pkd2", ["WT"], data, True)
    assert 'across 1 group: "WT".' in caption
    assert caption.endswith('"WT". Statistics need 2 or more groups.')


def _heading_text(heading):
    """Return (title, subtitle) text from the table heading components."""
    title, subtitle = heading
    return title.children, subtitle.children


def test_csv_header_without_stats_has_title_only():
    """Stats off: the CSV header is the title line only."""
    header = analysis._csv_header(
        "Pkd2", "PRJNA1", ["KO", "WT"], _caption_data(), False
    )
    assert header == "# Expression of Pkd2 in dataset PRJNA1 as log10(TPM+1) per group"


def test_csv_header_with_stats_adds_result_line():
    """Stats on: a second "#" line gives the test and p-value, comma-free."""
    header = analysis._csv_header("Pkd2", "PRJNA1", ["KO", "WT"], _caption_data(), True)
    lines = header.split("\n")
    assert lines[1] == "# Mann-Whitney U test across 2 groups: p = 0.00794"
    assert all(line.startswith("# ") and "," not in line for line in lines)


def test_csv_header_single_group_not_applicable():
    """One group: the stats line explains that no test was run."""
    data = _caption_data().query("genotype == 'WT'")
    header = analysis._csv_header("Pkd2", "PRJNA1", ["WT"], data, True)
    assert header.endswith(
        "# Statistical test not applicable because 2 or more groups are needed"
    )


def test_table_heading_without_stats():
    """Stats off: title line plus dataset and counts in the subtitle."""
    caption = analysis._table_heading(
        "Pkd2", "PRJNA1", ["KO", "WT"], _caption_data(), False
    )
    assert _heading_text(caption) == (
        "Pkd2 expression by group",
        "Dataset PRJNA1 \u00b7 10 samples \u00b7 2 groups",
    )


def test_table_heading_with_stats_matches_plot_subtitle():
    """Stats on: the subtitle ends with the same summary as the plot title."""
    caption = analysis._table_heading(
        "Pkd2", "PRJNA1", ["KO", "WT"], _caption_data(), True
    )
    _, subtitle = _heading_text(caption)
    assert subtitle.endswith("2 groups \u00b7 Mann-Whitney U, p=0.00794")


def test_table_heading_single_group_wording():
    """One group: singular wording and a note that no test ran."""
    data = _caption_data().query("genotype == 'WT'")
    caption = analysis._table_heading("Pkd2", "PRJNA1", ["WT"], data, True)
    _, subtitle = _heading_text(caption)
    assert subtitle == (
        "Dataset PRJNA1 \u00b7 5 samples \u00b7 1 group \u00b7 "
        "Statistics need 2 or more groups"
    )


# --- Multi-gene heatmap (issue #65) -----------------------------------------


def _heatmap_rows(n_per_group=6, genes=("Pkd1", "Lcn2", "Kap")):
    """Long TPM rows as _get_heatmap_data returns them.

    Lcn2 is up in KO, Pkd1 varies the same way in both groups, and Kap is
    identical in every sample.
    """
    rows = []
    for g_index, group in enumerate(["KO", "WT"]):
        for i in range(n_per_group):
            for gene in genes:
                tpm = {"Pkd1": 10.0 + i, "Lcn2": 10.0 + i, "Kap": 5.0}[gene]
                if gene == "Lcn2" and group == "KO":
                    tpm *= 8
                rows.append(
                    {
                        "run": f"SRR{g_index}{i}",
                        "gene": gene,
                        "TPM": tpm,
                        "genotype": group,
                        "sex": "female" if i % 2 else "male",
                        "age": "1 month",
                    }
                )
    return pd.DataFrame(rows)


def test_url_gene_candidates_accepts_lists_and_repeats():
    """?gene= takes one gene, a list, or repeats; order kept, no dupes."""
    assert analysis._url_gene_candidates("?gene=Pkd1") == ["Pkd1"]
    assert analysis._url_gene_candidates("?gene=Pkd1,%20Pkd2&gene=Lcn2&gene=Pkd1") == [
        "Pkd1",
        "Pkd2",
        "Lcn2",
    ]
    assert analysis._url_gene_candidates("") == []
    assert analysis._url_gene_candidates("?datasets=PRJNA1") == []


@pytest.mark.parametrize(
    "query",
    [
        "?gene=Pkd1,Pkd2,Lcn2",
        "?gene=Pkd1;Pkd2;Lcn2",
        "?gene=Pkd1+Pkd2+Lcn2",
        "?gene=Pkd1%20Pkd2%20Lcn2",
        "?gene=Pkd1%2C%20Pkd2%3B%20Lcn2",
        "?gene=Pkd1&gene=Pkd2;Lcn2",
        "?gene=Pkd1,,Pkd2,%20,Lcn2,",
        "?gene=Pkd1,pkd1,Pkd2,PKD1,Lcn2",
    ],
)
def test_url_gene_candidates_accepts_every_list_separator(query):
    """?gene= splits on commas, semicolons and spaces, like a pasted list."""
    assert analysis._url_gene_candidates(query) == ["Pkd1", "Pkd2", "Lcn2"]


def test_as_gene_list_handles_string_list_and_empty():
    """The dropdown value may be a string, a list or empty."""
    assert analysis._as_gene_list("Pkd1") == ["Pkd1"]
    assert analysis._as_gene_list(["Pkd1", "Pkd2", "Pkd1", None]) == ["Pkd1", "Pkd2"]
    assert analysis._as_gene_list(None) == []
    assert analysis._as_gene_list([]) == []


def test_download_name_counts_heatmap_genes():
    """Up to three genes are named in the file name; more are counted."""
    assert analysis._download_name("PRJNA1", ["Pkd1"]) == "PRJNA1_Pkd1"
    assert analysis._download_name("PRJNA1", ["A", "B"]) == "PRJNA1_heatmap_2_genes"
    many = [f"G{i}" for i in range(50)]
    assert analysis._download_name("PRJNA1", many) == "PRJNA1_heatmap_50_genes"
    assert analysis._download_name(None, ["Pkd1"]) == ""


def test_age_label_matches_age_filter_labels():
    """Sample age labels use the same wording as the age filter options."""
    assert analysis._age_label(30, 30, None) == analysis._fmt(30, 30)
    assert analysis._age_label(None, None, "Not applicable") == "Not applicable"
    assert analysis._age_label(None, None, "") == "Not provided"
    assert analysis._age_label(None, None, None) == "Not provided"


def test_stable_palette_follows_all_options():
    """Colours come from the full options list, matching the violin plot."""
    options = [{"label": g, "value": g} for g in ["KO", "WT"]]
    palette = analysis._stable_palette(options)
    assert palette == {
        "KO": analysis.DEFAULT_COLORS[0],
        "WT": analysis.DEFAULT_COLORS[1],
    }


def test_heatmap_caption_names_genes_blank_and_missing():
    """The caption lists plotted, blank (no variation) and missing genes."""
    caption = analysis._heatmap_caption(
        ["Pkd1", "Lcn2", "Kap", "Nope"], _heatmap_rows(), ["KO", "WT"], False
    )
    assert "for 3 genes (Pkd1, Lcn2, Kap) in 12 samples from 2 groups" in caption
    assert "does not vary across these samples: Kap." in caption
    assert "No data for: Nope." in caption
    assert "Stars" not in caption


def test_heatmap_caption_stats_say_what_and_how():
    """With stats on, the caption names hits and that BH is not genome-wide."""
    caption = analysis._heatmap_caption(
        ["Pkd1", "Lcn2", "Kap"], _heatmap_rows(), ["KO", "WT"], True
    )
    assert "Stars mark genes that differ between groups" in caption
    assert "Benjamini-Hochberg adjusted across the 2 genes tested here only" in caption
    assert "not genome-wide" in caption
    assert "Lcn2 (adjusted p = " in caption
    assert "Pkd1 (adjusted p" not in caption
    assert caption.endswith("Only groups were tested; sex and age were not.")


def test_heatmap_stats_sentence_without_hits():
    """No significant gene gives an explicit 'no gene differs' sentence."""
    rows = _heatmap_rows(n_per_group=3)
    sentence = analysis._heatmap_stats_sentence(rows, ["KO", "WT"])
    assert sentence.startswith("No gene differs between groups at adjusted p < 0.05")
    assert sentence.endswith("Only groups were tested; sex and age were not.")


def _plot_args():
    """Positional arguments for update_plot after the gene value."""
    return (
        ["KO", "WT"],
        ["kidney"],
        ["female", "male"],
        ["30:30"],
        "no",
        ["sex", "age"],
        [{"label": g, "value": g} for g in ["KO", "WT"]],
        [{"label": "1 month", "value": "30:30"}],
    )


def test_update_plot_one_gene_keeps_violin(monkeypatch):
    """A single gene still renders the violin plot in its 16:9 box."""
    rows = _heatmap_rows()
    monkeypatch.setattr(
        analysis,
        "_get_tpm_data",
        lambda *a: rows[rows.gene == "Lcn2"][["genotype", "TPM"]],
    )
    monkeypatch.setattr(analysis, "_get_tpm_range", lambda *a: (0.0, 2.0))
    fig, meta, caption, style, container_class = analysis.update_plot(
        "PRJNA1", ["Lcn2"], *_plot_args()
    )
    assert not isinstance(fig, dict)  # update_plot returns {} with no dataset
    assert {t.type for t in fig.data} >= {"violin"}
    assert meta == "PRJNA1_Lcn2"
    assert caption.startswith("Violin plot")
    assert style == analysis._VIOLIN_GRAPH_STYLE
    assert container_class == ""


def test_update_plot_several_genes_draws_heatmap(monkeypatch):
    """Two or more genes render the heatmap at its own height."""
    rows = _heatmap_rows()
    monkeypatch.setattr(analysis, "_get_heatmap_data", lambda *a: rows)
    fig, meta, caption, style, container_class = analysis.update_plot(
        "PRJNA1", ["Pkd1", "Lcn2", "Kap"], *_plot_args()
    )
    assert not isinstance(fig, dict)  # update_plot returns {} with no dataset
    heatmaps = [t for t in fig.data if t.type == "heatmap"]
    assert len(heatmaps) == 4  # group, sex and age tracks plus the main heatmap
    assert meta == "PRJNA1_heatmap_3_genes"
    assert caption.startswith("Heatmap of log₂(TPM + 1)")
    assert style["height"] == f"{fig.layout.height}px"
    assert container_class == "plot-heatmap"


def test_update_plot_heatmap_uses_violin_group_colours(monkeypatch):
    """The group track uses the same colours as the violin plot."""
    rows = _heatmap_rows()
    monkeypatch.setattr(analysis, "_get_heatmap_data", lambda *a: rows)
    fig = analysis.update_plot("PRJNA1", ["Pkd1", "Lcn2"], *_plot_args())[0]
    assert not isinstance(fig, dict)  # update_plot returns {} with no dataset
    legend = {t.name: t.marker.color for t in fig.data if t.legendgroup == "genotype"}
    assert legend == {
        "KO": analysis.DEFAULT_COLORS[0],
        "WT": analysis.DEFAULT_COLORS[1],
    }


def test_update_plot_heatmap_stats_follow_toggle(monkeypatch):
    """The 'Add statistics' toggle turns the heatmap stars on."""
    rows = _heatmap_rows()
    monkeypatch.setattr(analysis, "_get_heatmap_data", lambda *a: rows)
    groups, types, sexes, ages, _, tracks, group_opts, age_opts = _plot_args()
    fig, _, caption, _, _ = analysis.update_plot(
        "PRJNA1",
        ["Pkd1", "Lcn2"],
        groups,
        types,
        sexes,
        ages,
        "yes",
        tracks,
        group_opts,
        age_opts,
    )
    assert not isinstance(fig, dict)  # update_plot returns {} with no dataset
    assert (
        "Statistics (stars): Group differences only (Sex and Age not tested)"
        in fig.layout.title.text
    )
    assert "Stars mark genes" in caption


def _message_text(fig):
    """Return the text of a message figure (no traces, axes hidden)."""
    assert not fig.data
    assert fig.layout.xaxis.visible is False and fig.layout.yaxis.visible is False
    (annotation,) = fig.layout.annotations
    return annotation.text


def test_update_plot_empty_filter_shows_message_in_plot():
    """A plot filter with nothing selected explains itself in the plot area."""
    groups, types, sexes, ages, stats, tracks, group_opts, age_opts = _plot_args()
    fig, _, caption, _, _ = analysis.update_plot(
        "PRJNA1",
        ["Pkd1"],
        [],
        types,
        sexes,
        ages,
        stats,
        tracks,
        group_opts,
        age_opts,
    )
    assert not isinstance(fig, dict)  # update_plot returns {} with no dataset
    assert caption == analysis._NO_FILTER_VALUES_MESSAGE
    assert _message_text(fig) == caption


def test_update_plot_no_matching_samples_shows_message_in_plot(monkeypatch):
    """No matching samples is said in the plot area, not only the caption."""
    monkeypatch.setattr(
        analysis, "_get_heatmap_data", lambda *a: _heatmap_rows().iloc[0:0]
    )
    fig, _, caption, _, _ = analysis.update_plot(
        "PRJNA1", ["Pkd1", "Lcn2"], *_plot_args()
    )
    assert not isinstance(fig, dict)  # update_plot returns {} with no dataset
    assert caption.startswith("No samples match")
    assert _message_text(fig) == caption


def test_update_plot_over_gene_limit_explains_instead_of_trimming(monkeypatch):
    """Over the limit, nothing is plotted or queried; the caption says why."""
    called = []
    monkeypatch.setattr(analysis, "_get_heatmap_data", lambda *a: called.append(a))
    many = [f"G{i}" for i in range(analysis._MAX_HEATMAP_GENES + 5)]
    fig, _, caption, _, container_class = analysis.update_plot(
        "PRJNA1", many, *_plot_args()
    )
    assert not isinstance(fig, dict)  # update_plot returns {} with no dataset
    assert _message_text(fig) == caption.replace(". ", ".<br>")
    assert not called and container_class == ""
    assert caption == (
        f"{len(many)} genes are selected, which is more than the"
        f" {analysis._MAX_HEATMAP_GENES} the heatmap can show."
        " Remove some genes to plot."
    )


def test_update_plot_at_gene_limit_still_plots(monkeypatch):
    """Exactly the limit is allowed."""
    monkeypatch.setattr(analysis, "_get_heatmap_data", lambda *a: _heatmap_rows())
    genes = [f"G{i}" for i in range(analysis._MAX_HEATMAP_GENES - 3)]
    genes += ["Pkd1", "Lcn2", "Kap"]
    fig = analysis.update_plot("PRJNA1", genes, *_plot_args())[0]
    assert not isinstance(fig, dict)  # update_plot returns {} with no dataset
    assert any(t.type == "heatmap" for t in fig.data)


def test_update_table_over_gene_limit_explains(monkeypatch):
    """The table gives the same message instead of a trimmed table."""
    called = []
    monkeypatch.setattr(analysis, "_get_heatmap_data", lambda *a: called.append(a))
    many = [f"G{i}" for i in range(analysis._MAX_HEATMAP_GENES + 1)]
    status, heading, table, csv_header = analysis.update_table(
        "PRJNA1", many, *_table_args(), "no"
    )
    assert status.startswith(f"{len(many)} genes are selected")
    assert heading == [] and table == [] and csv_header == "" and not called


def test_update_plot_without_genes_prompts_for_genes():
    """Clearing every gene gives an empty plot and a prompt, not an error."""
    fig, meta, caption, style, _ = analysis.update_plot("PRJNA1", [], *_plot_args())
    assert not isinstance(fig, dict)  # update_plot returns {} with no dataset
    assert meta == ""
    assert caption == analysis._NO_GENES_MESSAGE
    assert _message_text(fig) == caption
    assert style == analysis._VIOLIN_GRAPH_STYLE


def test_update_plot_without_dataset_stays_silent():
    """With no dataset selected yet, nothing is shown or announced."""
    fig, _, caption, _, _ = analysis.update_plot(None, ["Pkd1"], *_plot_args())
    assert fig == {} and caption == ""


def _cell_text(cell):
    """Return a table cell's text."""
    return cell.children if isinstance(cell.children, str) else str(cell.children)


def _table_args():
    """Positional arguments for update_table after the gene value."""
    return (["KO", "WT"], ["kidney"], ["female", "male"], ["30:30"])


def test_update_table_several_genes_is_wide_per_sample(monkeypatch):
    """Several genes give one row per sample and one TPM column per gene."""
    rows = _heatmap_rows()
    monkeypatch.setattr(analysis, "_get_heatmap_data", lambda *a: rows)
    status, heading, table, csv_header = analysis.update_table(
        "PRJNA1", ["Pkd1", "Lcn2"], *_table_args(), "no"
    )
    assert status == ""
    header = [th.children for th in table[0].children.children]
    assert header == ["Sample", "Group", "Sex", "Age", "Pkd1 TPM", "Lcn2 TPM"]
    body = table[1].children
    assert len(body) == 12
    first = [_cell_text(td) for td in body[0].children]
    assert first == ["SRR00", "KO", "male", "1 month", "10.00", "80.00"]
    # Samples are grouped: all KO rows come before WT rows.
    groups = [_cell_text(tr.children[1]) for tr in body]
    assert groups == ["KO"] * 6 + ["WT"] * 6
    assert csv_header == "# Expression of 2 genes in dataset PRJNA1 as TPM per sample"
    title, subtitle = _heading_text(heading)
    assert title == "Expression of 2 genes by group"
    assert subtitle == "Dataset PRJNA1 · 12 samples · 2 groups · TPM per sample"


def test_update_table_several_genes_stats_in_heading_and_csv(monkeypatch):
    """With stats on, the heading counts hits and the CSV lists every gene."""
    rows = _heatmap_rows()
    monkeypatch.setattr(analysis, "_get_heatmap_data", lambda *a: rows)
    _, heading, _, csv_header = analysis.update_table(
        "PRJNA1", ["Pkd1", "Lcn2", "Kap"], *_table_args(), "yes"
    )
    _, subtitle = _heading_text(heading)
    assert subtitle.endswith(
        "1 of 2 tested genes differ between groups"
        " (Mann-Whitney U with BH-adjusted p < 0.05)"
    )
    lines = csv_header.split("\n")
    assert lines[1].startswith(
        "# Group differences per gene (sex and age not tested): Mann-Whitney U test"
    )
    assert "not genome-wide" in lines[1]
    assert lines[2].startswith("# Pkd1: p = ")
    assert lines[3].startswith("# Lcn2: p = ") and "adjusted p = " in lines[3]
    assert lines[4] == "# Kap: not tested (no variation across samples)"
    assert all("," not in line for line in lines)


def test_heatmap_table_missing_value_is_empty_cell():
    """A gene with no value for a sample leaves that cell empty."""
    rows = _heatmap_rows()
    rows = rows[~((rows.run == "SRR00") & (rows.gene == "Lcn2"))]
    table = analysis._heatmap_table_rows(rows, ["Pkd1", "Lcn2"], ["KO", "WT"])
    first = [_cell_text(td) for td in table[1].children[0].children]
    assert first[-1] == ""


def test_update_table_one_gene_keeps_group_summary(monkeypatch):
    """A single gene still gives the per-group summary table."""
    rows = _heatmap_rows()
    monkeypatch.setattr(
        analysis,
        "_get_tpm_data",
        lambda *a: rows[rows.gene == "Lcn2"][["genotype", "TPM"]].copy(),
    )
    _, heading, table, _ = analysis.update_table(
        "PRJNA1", ["Lcn2"], *_table_args(), "no"
    )
    header = [th.children for th in table[0].children.children]
    assert header[0] == "Group (n)"
    assert _heading_text(heading)[0] == "Lcn2 expression by group"


@pytest.mark.parametrize("tpm", [[9.0, 99.0], [0.0, 3.0, 8.0, 20.0, 70.0]])
def test_summary_table_matches_violin_box(monkeypatch, tpm):
    """The table (and so the CSV) shows the quartiles the plot draws."""
    data = pd.DataFrame({"genotype": "WT", "TPM": tpm})
    monkeypatch.setattr(analysis, "_get_tpm_data", lambda *a: data.copy())
    _, types, sexes, ages = _table_args()
    _, _, table, _ = analysis.update_table(
        "PRJNA1", ["Lcn2"], ["WT"], types, sexes, ages, "no"
    )
    cells = table[1].children[0].children[1:]
    shown = [cell.children[0].children for cell in cells]

    fig = analysis.plot_tpm_violin_plotly(data, group_col="genotype")
    violin, box = fig.data[0], fig.data[1]
    drawn = [max(violin.y), box.q3[0], box.median[0], box.q1[0], min(violin.y)]
    assert shown == [f"{value:.4f}" for value in drawn]


def test_heatmap_caption_explains_hidden_track():
    """A track missing for every sample is named as not shown."""
    rows = _heatmap_rows()
    rows["sex"] = "Not provided"
    caption = analysis._heatmap_caption(["Pkd1", "Lcn2"], rows, ["KO", "WT"], True)
    assert "show each sample's group and age." in caption
    assert "Sex is not shown because it is not provided for any" in caption
    assert caption.endswith("Only groups were tested; age was not.")


def test_heatmap_caption_two_hidden_tracks():
    """Two hidden tracks are named together."""
    rows = _heatmap_rows()
    rows["sex"] = "Not provided"
    rows["age"] = "Not applicable"
    caption = analysis._heatmap_caption(["Pkd1", "Lcn2"], rows, ["KO", "WT"], True)
    assert "show each sample's group." in caption
    assert "Sex and Age are not shown because they are not provided" in caption
    assert caption.endswith("Only groups were tested.")


def test_update_plot_drops_track_missing_for_all_samples(monkeypatch):
    """The page's heatmap leaves out a sex track with no data."""
    rows = _heatmap_rows()
    rows["sex"] = "Not provided"
    monkeypatch.setattr(analysis, "_get_heatmap_data", lambda *a: rows)
    fig = analysis.update_plot("PRJNA1", ["Pkd1", "Lcn2"], *_plot_args())[0]
    assert not isinstance(fig, dict)  # update_plot returns {} with no dataset
    tracks = [t.y[0] for t in fig.data if t.type == "heatmap"][:-1]
    assert tracks == ["Group", "Age"]


def _tracks_args(tracks):
    """update_plot arguments with the given heatmap-track choice."""
    groups, types, sexes, ages, stats, _, group_opts, age_opts = _plot_args()
    return (groups, types, sexes, ages, stats, tracks, group_opts, age_opts)


def test_unticked_track_is_left_off_heatmap(monkeypatch):
    """Unticking Sex removes its track even though the data has sex."""
    monkeypatch.setattr(analysis, "_get_heatmap_data", lambda *a: _heatmap_rows())
    fig, _, caption, _, _ = analysis.update_plot(
        "PRJNA1", ["Pkd1", "Lcn2"], *_tracks_args(["age"])
    )
    assert not isinstance(fig, dict)  # update_plot returns {} with no dataset
    tracks = [t.y[0] for t in fig.data if t.type == "heatmap"][:-1]
    assert tracks == ["Group", "Age"]
    assert "show each sample's group and age." in caption
    # Left off by choice, so no "not provided" explanation.
    assert "not shown because" not in caption


def test_unticking_all_tracks_keeps_group(monkeypatch):
    """With every track unticked, Group is still drawn; samples unchanged."""
    rows = _heatmap_rows()
    monkeypatch.setattr(analysis, "_get_heatmap_data", lambda *a: rows)
    fig = analysis.update_plot("PRJNA1", ["Pkd1", "Lcn2"], *_tracks_args([]))[0]
    assert not isinstance(fig, dict)  # update_plot returns {} with no dataset
    tracks = [t.y[0] for t in fig.data if t.type == "heatmap"][:-1]
    assert tracks == ["Group"]
    assert len(fig.data[-1].x) == rows["run"].nunique()


def test_chosen_tracks_defaults_to_all():
    """Before the checklist renders (None), all tracks are drawn."""
    assert analysis._chosen_tracks(None) == ["genotype", "sex", "age"]
    assert analysis._chosen_tracks(["age", "sex"]) == ["genotype", "sex", "age"]


def test_heatmap_tracks_control_only_for_several_genes():
    """The track checklist is shown for a heatmap, hidden for one gene."""
    sexes, ages = ["female", "male"], ["21:21"]
    style, options = analysis.toggle_heatmap_tracks(["Pkd1", "Lcn2"], sexes, ages)
    assert style == {}
    assert [o["value"] for o in options] == ["sex", "age"]
    for genes in (["Pkd1"], []):
        style, _ = analysis.toggle_heatmap_tracks(genes, sexes, ages)
        assert style == {"display": "none"}


def test_heatmap_tracks_drop_all_missing_track():
    """A track whose selected values are all missing loses its checkbox."""
    genes = ["Pkd1", "Lcn2"]
    style, options = analysis.toggle_heatmap_tracks(
        genes, ["Not provided"], ["21:21", "raw:Not provided"]
    )
    assert style == {}
    assert [o["value"] for o in options] == ["age"]
    _, options = analysis.toggle_heatmap_tracks(
        genes, ["Not provided", "male"], ["raw:Not applicable"]
    )
    assert [o["value"] for o in options] == ["sex"]


def test_heatmap_tracks_hidden_when_no_track_left():
    """With both tracks all missing, the whole checklist is hidden."""
    style, options = analysis.toggle_heatmap_tracks(
        ["Pkd1", "Lcn2"], ["Not applicable"], ["raw:", "raw:Not provided"]
    )
    assert style == {"display": "none"}
    assert options == []


def test_heatmap_tracks_kept_for_empty_selection():
    """An empty filter keeps its checkbox; the plot shows a filter message."""
    assert analysis._available_tracks([], None) == ["sex", "age"]


def test_gene_options_empty_until_user_types(monkeypatch):
    """No search lists only kept genes, never the first genes alphabetically."""
    searched = []
    monkeypatch.setattr(
        analysis,
        "_search_genes",
        lambda term, bp: searched.append((term, bp)) or ["Pkd1"],
    )
    monkeypatch.setattr(analysis, "_genes_in_dataset", lambda genes, bp: genes)
    assert analysis.filter_gene_options("", "PRJNA1", [], "") == []
    assert analysis.filter_gene_options(None, "PRJNA1", ["Lcn2"], "") == [
        {"label": "Lcn2", "value": "Lcn2"}
    ]
    assert searched == []
    options = analysis.filter_gene_options("Pkd", "PRJNA1", ["Lcn2"], "")
    assert [o["value"] for o in options] == ["Lcn2", "Pkd1"]
    assert searched == [("Pkd", "PRJNA1")]


def test_gene_options_drop_genes_not_in_dataset(monkeypatch):
    """Selected genes without data in the dataset are not kept as options."""
    monkeypatch.setattr(analysis, "_search_genes", lambda term, bp: [])
    monkeypatch.setattr(
        analysis,
        "_genes_in_dataset",
        lambda genes, bp: [g for g in genes if g == "Pkd1"],
    )
    options = analysis.filter_gene_options(None, "PRJNA1", ["PKD1", "Pkd1"], "")
    assert [o["value"] for o in options] == ["Pkd1"]


def _stub_selector_queries(monkeypatch):
    """Stub the dataset queries update_selectors makes."""
    monkeypatch.setattr(analysis, "_get_genotypes", lambda bp: ["WT"])
    monkeypatch.setattr(analysis, "_get_sample_types_for_dataset", lambda bp: [])
    monkeypatch.setattr(analysis, "_get_sexes_for_dataset", lambda bp: [])
    monkeypatch.setattr(analysis, "_get_age_ranges_for_dataset", lambda bp: [])
    monkeypatch.setattr(analysis, "_genes_in_dataset", lambda genes, bp: genes)


def test_no_default_gene_without_url(monkeypatch):
    """Without a gene in the URL, the gene box starts empty."""
    _stub_selector_queries(monkeypatch)
    genes, *_, applied = analysis.update_selectors("PRJNA1", [], "", False)
    assert genes == []
    assert applied is True


def test_url_genes_still_preselected(monkeypatch):
    """Genes from the home page (URL) are still selected on first load."""
    _stub_selector_queries(monkeypatch)
    monkeypatch.setattr(
        analysis, "_resolve_url_genes", lambda url, bp=None: ["Pkd1", "Pkd2"]
    )
    genes = analysis.update_selectors("PRJNA1", [], "?gene=Pkd1,Pkd2", False)[0]
    assert genes == ["Pkd1", "Pkd2"]


@pytest.mark.parametrize(
    "current, url, applied",
    [
        ([], "?gene=Pkd1,Pkd2", False),  # first load from a link
        (["Pkd1", "Pkd2"], "", True),  # later dataset change
    ],
)
def test_selected_genes_sent_with_matching_options(monkeypatch, current, url, applied):
    """The gene value and options go out together.

    Dash 4's dropdown drops a value missing from its options; when the value
    arrived before update_gene_search's options, the first load from a
    ?gene= link selected nothing and plotted nothing.
    """
    _stub_selector_queries(monkeypatch)
    monkeypatch.setattr(
        analysis, "_resolve_url_genes", lambda url, bp=None: ["Pkd1", "Pkd2"]
    )
    genes, options, *_ = analysis.update_selectors("PRJNA1", current, url, applied)
    assert genes == ["Pkd1", "Pkd2"]
    assert [option["value"] for option in options] == genes


def test_url_genes_use_the_spelling_of_the_selected_dataset(monkeypatch):
    """A link with mouse casing ("pkd1", "Pkd2") opens a human dataset with
    the human genes selected, instead of dropping them."""
    _stub_selector_queries(monkeypatch)
    _stub_gene_table(
        monkeypatch, ["Pkd1", "Pkd2", "PKD1", "PKD2"], dataset_genes=["PKD1", "PKD2"]
    )
    genes = analysis.update_selectors("PRJNA1", [], "?gene=pkd1,Pkd2", False)[0]
    assert genes == ["PKD1", "PKD2"]


def test_url_genes_kept_as_options_in_dataset_spelling(monkeypatch):
    """URL genes stay in the dropdown options in the dataset's spelling."""
    _stub_gene_table(monkeypatch, ["Pkd1", "PKD1"], dataset_genes=["PKD1"])
    monkeypatch.setattr(analysis, "_genes_in_dataset", lambda genes, bp: genes)
    monkeypatch.setattr(analysis, "_search_genes", lambda term, bp: [])
    options = analysis.filter_gene_options(None, "PRJNA1", [], "?gene=Pkd1")
    assert [o["value"] for o in options] == ["PKD1"]


def test_selected_genes_not_in_new_dataset_are_dropped(monkeypatch):
    """Switching dataset keeps only the selected genes that dataset has."""
    _stub_selector_queries(monkeypatch)
    monkeypatch.setattr(
        analysis,
        "_genes_in_dataset",
        lambda genes, bp: [g for g in genes if g != "PKD1"],
    )
    genes = analysis.update_selectors("PRJNA1", ["PKD1", "Pkd2"], "", True)[0]
    assert genes == ["Pkd2"]


def test_split_gene_list_accepts_spaces_commas_and_mixed():
    """Pasted lists split on commas, semicolons and whitespace, deduplicated."""
    assert analysis._split_gene_list("Pkd1 Pkd2") == ["Pkd1", "Pkd2"]
    assert analysis._split_gene_list("Pkd1,Pkd2, Lcn2") == ["Pkd1", "Pkd2", "Lcn2"]
    assert analysis._split_gene_list(" Pkd1 ,\tPkd2;; pkd1 ") == ["Pkd1", "Pkd2"]
    assert analysis._split_gene_list("") == []
    assert analysis._has_gene_separator("Pkd1 Pkd2")
    assert not analysis._has_gene_separator("Pkd1")
    assert not analysis._has_gene_separator(None)


def _stub_gene_table(monkeypatch, genes, dataset_genes=None):
    """Resolve names case-insensitively against a fixed gene table.

    With a bioproject, only dataset_genes match (default: every gene). An
    exact spelling wins over a case-insensitive one, as in the real lookup.
    """
    in_dataset = genes if dataset_genes is None else dataset_genes

    def resolve(names, bioproject=None):
        pool = in_dataset if bioproject else genes
        by_lower = {g.lower(): g for g in sorted(pool)}
        return [
            n if n in pool else by_lower[n.lower()]
            for n in names
            if n.lower() in by_lower
        ]

    monkeypatch.setattr(analysis, "_resolve_gene_names", resolve)


def test_pasted_gene_list_adds_genes_and_clears_search(monkeypatch):
    """A pasted list is added after the current genes in database spelling."""
    _stub_gene_table(monkeypatch, ["Pkd1", "Pkd2", "Lcn2"])
    value, search, status = analysis.add_pasted_genes(
        "pkd2, Lcn2 Pkd1", "PRJNA1", ["Pkd1"]
    )
    assert value == ["Pkd1", "Pkd2", "Lcn2"]
    assert search == ""
    assert status == "Added 2 genes."


def test_pasted_gene_list_reports_names_not_found(monkeypatch):
    """Names that match no gene are listed; found genes are still added."""
    _stub_gene_table(monkeypatch, ["Pkd1"])
    value, search, status = analysis.add_pasted_genes("Pkd1 Fake1,Fake2", "PRJNA1", [])
    assert value == ["Pkd1"]
    assert search == ""
    assert status == "Added 1 gene. Unknown gene names: Fake1, Fake2."


def test_pasted_gene_list_with_no_matches_keeps_text(monkeypatch):
    """With no matching gene the box keeps the text and says none were found."""
    _stub_gene_table(monkeypatch, ["Pkd1"])
    value, search, status = analysis.add_pasted_genes("Fake1 Fake2", "PRJNA1", ["Pkd1"])
    assert value is analysis.no_update
    # The paste was cancelled in the browser, so the text is put in the box.
    assert search == "Fake1 Fake2"
    assert status == "No genes added. Unknown gene names: Fake1, Fake2."
    # After Enter the text is already in the box and stays there.
    value, search, status = analysis.add_pasted_genes(
        "Fake1 Fake2", "PRJNA1", ["Pkd1"], "enter"
    )
    assert search is analysis.no_update
    assert status == "No genes added. Unknown gene names: Fake1, Fake2."


def _no_search_results(monkeypatch):
    """Stub the option lookups gene_search_update makes."""
    monkeypatch.setattr(analysis, "_genes_in_dataset", lambda genes, bp: genes)
    monkeypatch.setattr(analysis, "_resolve_url_genes", lambda url, bp=None: [])
    monkeypatch.setattr(analysis, "_search_genes", lambda t, bp: [])


def test_typing_never_adds_genes(monkeypatch):
    """Typing, even "Pkd1 " or "Pkd1, Pkd2", only searches; nothing is added."""
    _stub_gene_table(monkeypatch, ["Pkd1", "Pkd2"])
    _no_search_results(monkeypatch)
    for typed in ("Pkd", "pkd1 ", "Pkd1, Pkd2"):
        _, value, search, status = analysis.gene_search_update(
            "gene-select", typed, None, "PRJNA1", ["Lcn2"], ""
        )
        assert value is analysis.no_update
        assert search is analysis.no_update
        # Typing clears an earlier paste report.
        assert status == ""


def test_enter_adds_an_exact_gene_name(monkeypatch):
    """Enter on an exact name (any case) adds it and clears the box."""
    _stub_gene_table(monkeypatch, ["Pkd1", "Pkd1l1"])
    _no_search_results(monkeypatch)
    options, value, search, status = analysis.gene_search_update(
        "gene-text-submit",
        "pkd1",
        {"text": "pkd1", "source": "enter", "n": 1},
        "PRJNA1",
        ["Pkd1l1"],
        "",
    )
    assert value == ["Pkd1l1", "Pkd1"]
    assert [o["value"] for o in options] == ["Pkd1l1", "Pkd1"]
    assert search == ""
    assert status == "Added 1 gene."


def test_enter_on_a_partial_name_adds_nothing(monkeypatch):
    """Unlike Dash's own Enter, a partial name does not pick the first option."""
    _stub_gene_table(monkeypatch, ["Pkd1"])
    value, search, status = analysis.add_pasted_genes("Pkd", "PRJNA1", [], "enter")
    assert value is analysis.no_update
    assert search is analysis.no_update
    assert status == "No genes added. Unknown gene names: Pkd."


def test_enter_on_a_selected_gene_keeps_it(monkeypatch):
    """Enter never deselects: a gene already chosen stays chosen."""
    _stub_gene_table(monkeypatch, ["Pkd1"])
    value, search, status = analysis.add_pasted_genes(
        "Pkd1", "PRJNA1", ["Pkd1"], "enter"
    )
    assert value == ["Pkd1"]
    assert search == ""
    assert status == "Pkd1 is already selected."


def test_single_pasted_non_gene_becomes_a_search(monkeypatch):
    """Pasting one name that is no gene puts it in the box as a search."""
    _stub_gene_table(monkeypatch, ["Pkd1"])
    assert analysis.add_pasted_genes("Pkd", "PRJNA1", []) == (
        analysis.no_update,
        "Pkd",
        "",
    )
    value, search, _ = analysis.add_pasted_genes("pkd1", "PRJNA1", [])
    assert value == ["Pkd1"] and search == ""


def test_gene_options_skip_search_for_pasted_list(monkeypatch):
    """A pasted list is not sent to the prefix search."""
    searched = []
    monkeypatch.setattr(
        analysis, "_search_genes", lambda t, bp: searched.append(t) or []
    )
    analysis.filter_gene_options("Pkd1, Pkd2", "PRJNA1", [], "")
    assert searched == []


def test_gene_search_sends_pasted_genes_as_options(monkeypatch):
    """Pasted genes come back in the options too, or Dash 4 drops them."""
    _stub_gene_table(monkeypatch, ["Pkd1", "Pkd2", "Lcn2", "Umod"])
    _no_search_results(monkeypatch)
    pasted = {"text": "Pkd1 Pkd2 Lcn2 Umod", "source": "paste", "n": 1}
    options, value, search, status = analysis.gene_search_update(
        "gene-text-submit", None, pasted, "PRJNA1", [], ""
    )
    assert value == ["Pkd1", "Pkd2", "Lcn2", "Umod"]
    assert [o["value"] for o in options] == value
    assert search == ""
    assert status == "Added 4 genes."
    # An empty box afterwards keeps the report.
    _, value, _, status = analysis.gene_search_update(
        "gene-select", "", pasted, "PRJNA1", value, ""
    )
    assert value is analysis.no_update and status is analysis.no_update


def test_pasted_genes_outside_the_dataset_are_not_added(monkeypatch):
    """A real gene with no data in the selected dataset is reported, not added."""
    _stub_gene_table(monkeypatch, ["Pkd1", "Umod"], dataset_genes=["Pkd1"])
    value, search, status = analysis.add_pasted_genes("Pkd1 Umod", "PRJNA1", [])
    assert value == ["Pkd1"]
    assert search == ""
    assert status == "Added 1 gene. Not in this dataset: Umod."


def test_pasted_list_reports_dataset_misses_apart_from_unknown_names(monkeypatch):
    """Real genes missing from the dataset are listed apart from non-genes."""
    _stub_gene_table(monkeypatch, ["Pkd1", "Umod"], dataset_genes=["Pkd1"])
    value, search, status = analysis.add_pasted_genes("Pkd1 umod AppApoe", "PRJNA1", [])
    assert value == ["Pkd1"]
    assert search == ""
    assert status == (
        "Added 1 gene. Not in this dataset: Umod. Unknown gene names: AppApoe."
    )


def test_pasted_list_with_only_dataset_misses_keeps_text(monkeypatch):
    """With no gene in the dataset the text stays and the misses are listed."""
    _stub_gene_table(monkeypatch, ["Umod", "Lcn2"], dataset_genes=[])
    value, search, status = analysis.add_pasted_genes("Umod Lcn2", "PRJNA1", [])
    assert value is analysis.no_update
    assert search == "Umod Lcn2"
    assert status == "No genes added. Not in this dataset: Umod, Lcn2."


def test_pasted_genes_use_the_spelling_of_the_selected_dataset(monkeypatch):
    """Mouse "Pkd1" and human "PKD1" share a name; the dataset's one is used."""
    _stub_gene_table(
        monkeypatch, ["Pkd1", "Pkd2", "PKD1", "PKD2"], dataset_genes=["PKD1", "PKD2"]
    )
    value, search, status = analysis.add_pasted_genes("pkd1, Pkd2", "PRJNA1", [])
    assert value == ["PKD1", "PKD2"]
    assert search == ""
    assert status == "Added 2 genes."


def test_resolve_gene_names_prefers_the_exact_spelling(monkeypatch):
    """When mouse and human genes share a name, an exact match wins."""

    class _Query:
        def __init__(self, rows):
            self.rows = rows

        def filter(self, *args):
            return self

        def all(self):
            return self.rows

    class _Session:
        def query(self, *args):
            return _Query([("Pkd1",), ("PKD1",)])

        def close(self):
            pass

    monkeypatch.setattr(analysis, "SessionLocal", _Session)
    assert analysis._resolve_gene_names(["PKD1"]) == ["PKD1"]
    assert analysis._resolve_gene_names(["Pkd1"]) == ["Pkd1"]
    assert len(analysis._resolve_gene_names(["pkd1"])) == 1


def test_like_prefix_escapes_wildcards():
    """Typed % and _ match literally; the pattern only adds a trailing %."""
    assert analysis._like_prefix("pkd") == "pkd%"
    assert analysis._like_prefix("a_b%c") == "a\\_b\\%c%"
    assert analysis._like_prefix("x\\y") == "x\\\\y%"


def _note_text(note):
    """Join the text of the combined-runs note, including its link."""
    return "".join(getattr(part, "children", part) for part in note.children)


def test_combined_runs_note_explains_samples_with_several_runs(monkeypatch):
    """The note appears only for datasets whose samples combine runs."""
    counts = {"PRJNA1": (6, 6), "PRJNA2": (2, 6), "PRJNA3": (0, 6)}
    monkeypatch.setattr(analysis, "_count_combined_samples", counts.get)

    every = analysis.update_combined_runs_note("PRJNA1")
    assert not isinstance(every, list)
    assert _note_text(every) == (
        "Each sample in this dataset was sequenced in more than one run; runs"
        " are combined into one value per sample (see Research methodology)."
    )
    assert every.children[1].href == "/about#methodology"
    some = analysis.update_combined_runs_note("PRJNA2")
    assert _note_text(some).startswith("2 of the 6 samples in this dataset were")
    assert analysis.update_combined_runs_note("PRJNA3") == []
    assert analysis.update_combined_runs_note(None) == []


@compiles(NUMRANGE, "sqlite")
def _numrange_on_sqlite(_type, _compiler, **_kwargs):
    """Let SQLite create Sample.age_range, which these tests leave empty."""
    return "TEXT"


@pytest.fixture
def two_id_gene_db(monkeypatch):
    """Point the page at a database where ABCA11P has two Ensembl IDs."""
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)
    with session() as setup:
        setup.add(Dataset(id=1, bioproject="PRJNA1"))
        for gene_id, (ensembl_id, name) in enumerate(
            [("ENSG1.1", "ABCA11P"), ("ENSG2.1", "ABCA11P"), ("ENSG3.1", "ABAT")], 1
        ):
            setup.add(Gene(id=gene_id, gene_id=ensembl_id, gene_name=name))
        for sample_id, genotype in enumerate(["KO", "KO", "WT", "WT"], 1):
            setup.add(
                Sample(
                    id=sample_id,
                    dataset_id=1,
                    genotype=genotype,
                    sample_type="Cell Line",
                    sex="Not provided",
                )
            )
            setup.add(Run(sample_id=sample_id, run=f"SRR{sample_id}"))
            for gene_id, tpm in enumerate([1.0, 2.0 * sample_id, 5.0 * sample_id], 1):
                setup.add(SampleGene(sample_id=sample_id, gene_id=gene_id, tpm=tpm))
        setup.commit()
    monkeypatch.setattr(analysis, "SessionLocal", session)


# Sample type, sex and age filters that match every sample in two_id_gene_db.
_TWO_ID_FILTERS: tuple[list[str], list[str], list[str]] = (
    ["Cell Line"],
    ["Not provided"],
    [],
)


@pytest.mark.usefixtures("two_id_gene_db")
def test_heatmap_data_sums_a_symbols_ensembl_ids():
    """A symbol with two Ensembl IDs gives one summed TPM per sample."""
    genes = ["ABAT", "ABCA11P"]
    df = analysis._get_heatmap_data("PRJNA1", genes, *_TWO_ID_FILTERS)
    assert not df.duplicated(["run", "gene"]).any()
    tpm = df.pivot(index="gene", columns="run", values="TPM")
    assert tpm.loc["ABCA11P"].tolist() == [3.0, 5.0, 7.0, 9.0]
    assert tpm.loc["ABAT"].tolist() == [5.0, 10.0, 15.0, 20.0]


@pytest.mark.usefixtures("two_id_gene_db")
def test_violin_data_counts_each_sample_once():
    """The violin plot gets one point per sample and a y-axis that fits it."""
    df = analysis._get_tpm_data("PRJNA1", "ABCA11P", *_TWO_ID_FILTERS)
    assert sorted(df["TPM"]) == [3.0, 5.0, 7.0, 9.0]
    assert analysis._get_tpm_range("PRJNA1", "ABCA11P") == pytest.approx(
        (math.log10(4), 1.0)
    )


def test_update_selectors_sends_plot_the_selected_genes(monkeypatch):
    """After a dataset change the plot gets the genes without the pause."""
    _stub_selector_queries(monkeypatch)
    selected, _options, plotted, *_ = analysis.update_selectors(
        "PRJNA1", ["Pkd1", "Pkd2"], "", True
    )
    assert selected == plotted == ["Pkd1", "Pkd2"]


def _open_analysis_with_stub_data(dash_duo, monkeypatch):
    """Open the Analysis page on one stubbed dataset.

    Returns the list of gene selections the heatmap data was queried for.
    """
    queried = []

    def heatmap_data(_bioproject, genes, *_filters):
        queried.append(list(genes))
        rows = _heatmap_rows()
        first = rows[rows.gene == rows.gene.iloc[0]]
        return pd.concat([first.assign(gene=gene) for gene in genes])

    _stub_selector_queries(monkeypatch)
    one_option = [{"label": "1 month", "value": "30:30"}]
    for name, stub in {
        "_get_genotypes": lambda bp: ["KO", "WT"],
        "_get_sample_types_for_dataset": lambda bp: ["kidney"],
        "_get_sexes_for_dataset": lambda bp: ["female", "male"],
        "_get_age_ranges_for_dataset": lambda bp: one_option,
        "_search_genes": lambda term, bp: [],
        "_get_dataset_table": lambda *a: [],
        "_choose_selected": lambda *a, **k: "PRJNA1",
        "_get_heatmap_data": heatmap_data,
    }.items():
        monkeypatch.setattr(analysis, name, stub)
    dash_duo.start_server(app)
    dash_duo.driver.get(dash_duo.server_url + "/analysis")
    dash_duo.wait_for_element("#gene-select")
    dash_duo.driver.execute_script(
        "window.dash_clientside.set_props('dataset-selected', {data: 'PRJNA1'});"
    )
    return queried


def test_quick_gene_picks_draw_only_the_final_selection(dash_duo, monkeypatch):
    """Genes added one after another redraw the plot once, with all of them."""
    queried = _open_analysis_with_stub_data(dash_duo, monkeypatch)
    dash_duo.wait_for_contains_text("#expression-plot", "Type a gene name")
    pick_30_genes = """
        const done = arguments[arguments.length - 1];
        const genes = [];
        const timer = setInterval(() => {
            genes.push("G" + genes.length);
            window.dash_clientside.set_props("gene-select", {
                options: genes.map(g => ({label: g, value: g})),
                value: genes.slice(),
            });
            if (genes.length === 30) { clearInterval(timer); done(); }
        }, 50);
        """
    dash_duo.driver.execute_async_script(pick_30_genes)
    dash_duo.wait_for_contains_text("#expression-plot", "Expression of 30 genes")
    # The plot and the table each query once; nothing in between was drawn.
    assert {len(genes) for genes in queried} == {30}
