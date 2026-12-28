"""Tests for db/chat_tools.py helpers that need no database connection."""

import os
import subprocess
import sys

import pytest
from sqlalchemy import and_
from sqlalchemy.dialects import postgresql

from db import chat_tools, gene_search


def test_field_whitelist_rejects_unknown_columns():
    """Only whitelisted sample fields can be filtered or grouped on."""
    with pytest.raises(ValueError, match="Unknown field 'fastq_ftp'"):
        chat_tools._field("fastq_ftp")


def test_field_whitelist_maps_age_to_raw_text():
    """The model-facing 'age' field is the human-readable age_raw column."""
    assert chat_tools._field("age") is chat_tools.Sample.age_raw


def test_filter_conditions_skip_blank_values():
    """Empty or None filter values add no condition."""
    conditions = chat_tools._filter_conditions(
        {"sex": "female", "tissue": "", "strain": None}
    )
    assert len(conditions) == 1


def test_filter_conditions_reject_unknown_field():
    """A filter on a non-whitelisted field raises instead of being ignored."""
    with pytest.raises(ValueError):
        chat_tools._filter_conditions({"run_hash": "abc"})


def test_age_conditions_only_for_given_bounds():
    """Each supplied age bound adds one overlap condition."""
    assert len(chat_tools._age_conditions(None, None)) == 0
    assert len(chat_tools._age_conditions(10, None)) == 1
    assert len(chat_tools._age_conditions(10, 60)) == 2


# --- Gene names that differ only in case (human VCAM1, mouse Vcam1) ----------

HUMAN_AND_MOUSE = {"VCAM1", "Vcam1", "PKD1", "Pkd1", "Pkd2"}


@pytest.fixture(name="two_species_genes")
def fixture_two_species_genes(monkeypatch):
    """Replace the cached gene list with human and mouse spellings."""
    monkeypatch.setattr(gene_search, "get_valid_genes", lambda: HUMAN_AND_MOUSE)


@pytest.mark.usefixtures("two_species_genes")
def test_resolve_gene_keeps_the_exact_spelling():
    """A typed symbol that exists as written is used as written."""
    assert gene_search.resolve_gene("VCAM1").resolved_gene == "VCAM1"
    assert gene_search.resolve_gene("Vcam1").resolved_gene == "Vcam1"


@pytest.mark.usefixtures("two_species_genes")
def test_resolve_gene_case_variant_is_the_same_in_every_process():
    """Other casings resolve by sorted order, not set order (hash seed)."""
    result = gene_search.resolve_gene("vcam1")
    assert result.resolved_gene == "VCAM1"
    assert not result.corrected


def test_resolve_gene_is_stable_across_hash_seeds():
    """Separate Python processes (gunicorn workers) agree on the gene."""
    script = (
        "from db import gene_search;"
        f"gene_search.get_valid_genes = lambda: set({sorted(HUMAN_AND_MOUSE)!r});"
        "print(gene_search.resolve_gene('vcam1').resolved_gene)"
    )
    picks = {
        subprocess.run(
            [sys.executable, "-c", script],
            env={**os.environ, "PYTHONHASHSEED": str(seed)},
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        for seed in range(6)
    }
    assert picks == {"VCAM1"}


class _RecordingSession:
    """Stand-in for a SQLAlchemy session that records the query filters."""

    def __init__(self, rows):
        self.rows = rows
        self.filters = []

    def query(self, *_columns):
        """Start a query; returns itself so calls can be chained."""
        return self

    def join(self, *_args):
        """Ignore joins."""
        return self

    def filter(self, *conditions):
        """Record the WHERE conditions."""
        self.filters.extend(conditions)
        return self

    def group_by(self, *_args):
        """Ignore grouping."""
        return self

    def order_by(self, *_args):
        """Ignore ordering."""
        return self

    def limit(self, _count):
        """Ignore the row cap."""
        return self

    def distinct(self):
        """Ignore DISTINCT."""
        return self

    def all(self):
        """Return the canned rows."""
        return self.rows

    def close(self):
        """Nothing to release."""


@pytest.mark.usefixtures("two_species_genes")
def test_gene_summary_matches_human_and_mouse_spellings(monkeypatch):
    """A human-only filter still finds VCAM1 when Vcam1 was resolved."""
    session = _RecordingSession(
        [("PRJNA952259", "VCAM1", "Homo sapiens", 15, 22.3, 1.15, 0.0, 239.2)]
    )
    monkeypatch.setattr(chat_tools, "SessionLocal", lambda: session)
    monkeypatch.setattr(
        chat_tools,
        "resolve_gene",
        lambda gene: gene_search.GeneSearchResult(gene, "Vcam1", False),
    )

    result = chat_tools.gene_expression_summary(
        "Vcam1",
        group_by="scientific_name",
        filters={"scientific_name": "Homo sapiens"},
    )

    sql = str(
        and_(*session.filters).compile(
            dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}
        )
    )
    assert "lower(gene.gene_name) = 'vcam1'" in sql
    assert result["groups"][0]["gene"] == "VCAM1"
    assert result["groups"][0]["scientific_name"] == "Homo sapiens"


def test_datasets_with_matching_samples_filters_case_insensitively(monkeypatch):
    """Datasets, every filter field and the age bounds all go in the query."""
    session = _RecordingSession([("PRJNA1",)])
    monkeypatch.setattr(chat_tools, "SessionLocal", lambda: session)

    found = chat_tools.datasets_with_matching_samples(
        [" prjna1 ", "PRJNA2"],
        {"scientific_name": ["Mus musculus"], "sex": ["female", ""]},
        min_age_days=30,
    )

    sql = str(
        and_(*session.filters).compile(
            dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}
        )
    )
    assert found == {"PRJNA1"}
    assert "upper(dataset.bioproject) IN ('PRJNA1', 'PRJNA2')" in sql
    assert "lower(sample.scientific_name) IN ('mus musculus')" in sql
    assert "lower(sample.sex) IN ('female')" in sql
    assert "upper(sample.age_range) >= 30" in sql


def test_datasets_with_matching_samples_rejects_unknown_fields():
    """Only whitelisted sample fields can be checked."""
    with pytest.raises(ValueError):
        chat_tools.datasets_with_matching_samples(["PRJNA1"], {"run_hash": ["x"]})
