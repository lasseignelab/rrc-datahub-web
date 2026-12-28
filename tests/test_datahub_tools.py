"""Tests for db/datahub_tools.py: the tool definitions shared by the website
chat and the MCP server, the Analysis link builder, and run_tool's argument
checks. No database is needed: query functions are replaced where called."""

from dataclasses import replace
from urllib.parse import parse_qs

import pytest

from db import chat_tools, datahub_tools


def test_field_names_match_database_whitelist():
    """Tool schemas offer exactly the fields the database layer accepts."""
    assert set(datahub_tools.SAMPLE_FIELD_NAMES) == set(chat_tools.SAMPLE_FIELDS)


def test_every_tool_has_a_unique_name_title_and_closed_schema():
    """Each tool is complete, and its schema rejects unknown arguments."""
    names = [spec.name for spec in datahub_tools.TOOL_SPECS]
    assert len(names) == len(set(names))
    assert set(names) == set(datahub_tools.TOOLS_BY_NAME)
    for spec in datahub_tools.TOOL_SPECS:
        assert spec.title and spec.description
        assert spec.input_schema["type"] == "object"
        assert spec.input_schema["additionalProperties"] is False
        assert set(spec.input_schema["required"]) <= set(
            spec.input_schema["properties"]
        )


def test_filter_example_is_not_a_gene_variant():
    """The filters example no longer teaches gene symbol -> underlying_variant."""
    description = str(datahub_tools.FILTERS_SCHEMA["description"])
    assert "underlying_variant" not in description
    assert '"tissue": "kidney"' in description


def test_data_guide_carries_the_rules_every_model_needs():
    """The guidance shared with the MCP server keeps the key rules."""
    guide = datahub_tools.DATA_GUIDE
    assert "call gene_expression_summary first" in guide
    assert "never write an Analysis URL yourself" in guide
    assert "pass every gene the answer compares or lists" in guide
    assert "never show field, tool or parameter names" in guide
    # Website-only formatting stays out of it.
    assert "Markdown headings" not in guide
    assert "relative" not in guide


# --- run_tool ----------------------------------------------------------------


def test_run_tool_rejects_unknown_tools_and_non_objects():
    """Unknown tools and non-object arguments come back as errors."""
    assert "error" in datahub_tools.run_tool("drop_tables", {})
    assert "error" in datahub_tools.run_tool("analysis_link", ["PRJNA1"])


@pytest.mark.parametrize(
    "arguments",
    [
        {"datasets": [], "x": 1},  # unknown argument
        {"genes": ["Pkd1"]},  # missing required datasets
        {"datasets": "PRJNA1"},  # wrong type
        {"datasets": ["PRJNA1"], "min_age_days": "thirty"},
    ],
)
def test_run_tool_reports_schema_errors(arguments):
    """Arguments that don't match the schema are explained, not raised."""
    result = datahub_tools.run_tool("analysis_link", arguments)
    assert result["error"].startswith("Invalid arguments for analysis_link")


def test_run_tool_names_the_bad_field():
    """The error says which argument is wrong, so the model can fix it."""
    result = datahub_tools.run_tool("list_field_values", {"field": "fastq_ftp"})
    assert "$.field" in result["error"]


def test_run_tool_drops_nulls_before_validating(monkeypatch):
    """Explicit nulls mean "not given", also inside a filters map."""
    seen = {}

    def fake_find_datasets(**arguments):
        seen.update(arguments)
        return {"datasets": []}

    monkeypatch.setitem(
        datahub_tools.TOOLS_BY_NAME,
        "find_datasets",
        replace(
            datahub_tools.TOOLS_BY_NAME["find_datasets"], function=fake_find_datasets
        ),
    )
    result = datahub_tools.run_tool(
        "find_datasets",
        {"filters": {"sex": "female", "tissue": None}, "min_age_days": None},
    )
    assert result == {"datasets": []}
    assert seen == {"filters": {"sex": "female"}}


def test_run_tool_turns_value_errors_into_results(monkeypatch):
    """A query's ValueError (e.g. an unknown gene) reaches the model as text."""

    def unknown_gene(**_arguments):
        raise ValueError("Gene 'Xyz1' not found.")

    monkeypatch.setitem(
        datahub_tools.TOOLS_BY_NAME,
        "gene_expression_summary",
        replace(
            datahub_tools.TOOLS_BY_NAME["gene_expression_summary"],
            function=unknown_gene,
        ),
    )
    result = datahub_tools.run_tool("gene_expression_summary", {"gene": "Xyz1"})
    assert result == {"error": "Gene 'Xyz1' not found."}


def test_run_tool_passes_site_url_only_to_link_tools():
    """analysis_link gets an absolute url when a site_url is given."""
    result = datahub_tools.run_tool(
        "analysis_link", {"datasets": ["prjna1"]}, site_url="https://example.org/"
    )
    assert result == {"url": "https://example.org/analysis?datasets=PRJNA1"}
    assert datahub_tools.run_tool("analysis_link", {"datasets": ["prjna1"]}) == {
        "url": "/analysis?datasets=PRJNA1"
    }


# --- build_analysis_link -----------------------------------------------------


def test_build_analysis_link_encodes_filters():
    """Analysis links are URL-encoded so Markdown links cannot break."""
    url = datahub_tools.build_analysis_link(
        [" prjna1 ", "PRJNA2", "prjna1"],
        genes=["Pkd1"],
        sample_type=["kidney (whole)"],
        min_age_days=30,
    )
    assert url == (
        "/analysis?gene=Pkd1&datasets=PRJNA1%2CPRJNA2"
        "&sample_type=kidney+%28whole%29&min_age_days=30"
    )
    assert " " not in url and "(" not in url
    assert datahub_tools.build_analysis_link([]) == "/analysis"


def test_build_analysis_link_lists_several_genes():
    """Several genes go in one comma list, deduplicated, in the given order."""
    url = datahub_tools.build_analysis_link(
        ["PRJNA1"], genes=["Pkd1", " Pkd2 ", "pkd1", "", "Lcn2"]
    )
    assert url == "/analysis?gene=Pkd1%2CPkd2%2CLcn2&datasets=PRJNA1"


def test_build_analysis_link_caps_genes_at_the_heatmap_limit():
    """A link never selects more genes than the heatmap can draw."""
    genes = [f"Gene{number}" for number in range(datahub_tools.MAX_LINK_GENES + 5)]
    url = datahub_tools.build_analysis_link(["PRJNA1"], genes=genes)
    listed = parse_qs(url.split("?", 1)[1])["gene"][0].split(",")
    assert listed == genes[: datahub_tools.MAX_LINK_GENES]


# --- Analysis links never hide the datasets they name ------------------------

HUMAN, MOUSE = "PRJNA1225177", "PRJNA342113"
SPECIES = {HUMAN: "homo sapiens", MOUSE: "mus musculus"}
FEMALE_DATASETS = {MOUSE}


def _fake_matching(bioprojects, filters=None, min_age_days=None, max_age_days=None):
    """Stand-in for chat_tools.datasets_with_matching_samples.

    The human dataset is all Homo sapiens; only the mouse one has female
    samples; ages always match.
    """
    del min_age_days, max_age_days
    found = set()
    for bioproject in (b.strip().upper() for b in bioprojects):
        species = [v.lower() for v in (filters or {}).get("scientific_name", [])]
        sexes = [v.lower() for v in (filters or {}).get("sex", [])]
        if species and SPECIES[bioproject] not in species:
            continue
        if sexes and ("female" not in sexes or bioproject not in FEMALE_DATASETS):
            continue
        found.add(bioproject)
    return found


@pytest.fixture(name="fake_matching")
def fixture_fake_matching(monkeypatch):
    """Answer dataset-match checks without a database."""
    monkeypatch.setattr(chat_tools, "datasets_with_matching_samples", _fake_matching)


@pytest.mark.usefixtures("fake_matching")
def test_link_drops_species_filter_the_dataset_does_not_match():
    """The reported link: a human dataset with a mouse species filter."""
    result = datahub_tools.run_tool(
        "analysis_link",
        {"datasets": [HUMAN], "genes": ["AAMP"], "scientific_name": ["Mus musculus"]},
    )
    assert result["url"] == f"/analysis?gene=AAMP&datasets={HUMAN}"
    assert "scientific_name" in result["note"]


@pytest.mark.usefixtures("fake_matching")
def test_link_keeps_filters_every_dataset_matches():
    """Matching filters stay, and there is no note."""
    result = datahub_tools.analysis_link(
        datasets=[HUMAN], genes=["AAMP"], scientific_name=["Homo sapiens"]
    )
    assert result == {
        "url": f"/analysis?gene=AAMP&datasets={HUMAN}&scientific_name=Homo+sapiens"
    }


@pytest.mark.usefixtures("fake_matching")
def test_link_drops_only_the_filter_that_hides_a_dataset():
    """With a human and a mouse dataset, the species filter goes; a filter
    both match is kept."""
    dropped = datahub_tools.filters_hiding_datasets(
        {
            "datasets": [HUMAN, MOUSE],
            "scientific_name": ["Mus musculus"],
            "min_age_days": 30,
        }
    )
    assert dropped == ["scientific_name"]


def test_link_without_filters_skips_the_database(monkeypatch):
    """No filters means nothing to check, so no query runs."""

    def fail(*_args, **_kwargs):
        raise AssertionError("queried the database")

    monkeypatch.setattr(chat_tools, "datasets_with_matching_samples", fail)
    assert datahub_tools.analysis_link(datasets=[HUMAN]) == {
        "url": f"/analysis?datasets={HUMAN}"
    }
