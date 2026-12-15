"""Tests for etl/load.py: combining the sequencing runs of one sample."""

import csv

import pytest

from etl.load import (
    _check_all_runs_present,
    _combine_runs,
    _read_sample_runs,
    _run_weights,
)


def make_run(run, biosample="SAMN1", **overrides):
    """Return the metadata columns the run-combining code handles, as read."""
    row = {
        "run": run,
        "bioproject": "PRJNA1",
        "biosample": biosample,
        "experiment": "SRX1",
        "release_date": "2025-08-07 14:35:33",
        "load_date": "2025-02-18 10:56:17",
        "bases": "1000",
        "spots": "10",
        "avg_length": "100",
        "size_mb": "5",
        "fastq_ftp": f"ftp/{run}.fastq.gz",
        "fastq_md5": f"md5-{run}",
        "run_hash": f"hash-{run}",
        "read_hash": f"read-{run}",
        "genotype": "PKD1 KO",
    }
    return row | overrides


def write_metadata(folder, bioproject, rows):
    """Write rows as <folder>/<bioproject>/<bioproject>_transformed.tsv."""
    path = folder / bioproject / f"{bioproject}_transformed.tsv"
    path.parent.mkdir()
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0]), delimiter="\t")
        writer.writeheader()
        writer.writerows(rows)


def test_runs_are_grouped_by_biosample_within_a_dataset(tmp_path):
    """Runs group by BioSample; runs without one stay separate samples."""
    write_metadata(
        tmp_path,
        "PRJNA1",
        [
            make_run("SRR2"),
            make_run("SRR1"),
            make_run("SRR3", biosample="SAMN2"),
            make_run("SRR4", biosample="Not provided"),
            make_run("SRR5", biosample="Not provided"),
        ],
    )
    # The same BioSample reused by another dataset stays a separate sample.
    write_metadata(tmp_path, "PRJNA2", [make_run("SRR6", bioproject="PRJNA2")])

    samples = _read_sample_runs(tmp_path)

    assert [[row["run"] for row in runs] for runs in samples] == [
        ["SRR1", "SRR2"],
        ["SRR3"],
        ["SRR4"],
        ["SRR5"],
        ["SRR6"],
    ]


def test_single_run_metadata_is_unchanged():
    """A sample with one run keeps its metadata exactly."""
    row = make_run("SRR1", spots="Not provided")
    assert _combine_runs([row]) == row


def test_combined_runs_sum_join_and_keep_sample_metadata():
    """Read totals add up, accessions are listed, sample fields are kept."""
    combined = _combine_runs(
        [
            make_run("SRR1", spots="30", avg_length="100"),
            make_run(
                "SRR2",
                spots="10",
                avg_length="80",
                load_date="2025-02-17 00:00:00",
            ),
        ]
    )
    assert combined["run"] == "SRR1; SRR2"
    assert combined["fastq_md5"] == "md5-SRR1; md5-SRR2"
    assert combined["spots"] == "40"
    assert combined["bases"] == "2000"
    assert combined["avg_length"] == "95"
    assert combined["load_date"] == "2025-02-17 00:00:00"
    assert combined["genotype"] == "PKD1 KO"


def test_total_is_blank_when_a_run_has_no_value():
    """A partial read total would be wrong, so it is left blank."""
    combined = _combine_runs([make_run("SRR1"), make_run("SRR2", spots="Not provided")])
    assert combined["spots"] == ""


@pytest.mark.parametrize("column", ["genotype", "experiment"])
def test_runs_that_are_not_the_same_sample_are_rejected(column):
    """Runs that differ in genotype or library are never averaged."""
    with pytest.raises(ValueError, match=f"SAMN1 but differ in '{column}'"):
        _combine_runs([make_run("SRR1"), make_run("SRR2", **{column: "other"})])


def test_run_weights_follow_read_depth():
    """A run's weight is its share of the sample's reads."""
    runs = [make_run("SRR1", spots="30"), make_run("SRR2", spots="10")]
    assert _run_weights(runs) == {"SRR1": 0.75, "SRR2": 0.25}
    assert _run_weights([make_run("SRR1")]) == {"SRR1": 1.0}


def test_runs_weigh_the_same_when_depth_is_missing():
    """Without every read count, the runs count equally."""
    runs = [make_run("SRR1", spots="30"), make_run("SRR2", spots="Not provided")]
    assert _run_weights(runs) == {"SRR1": 0.5, "SRR2": 0.5}


def test_tpm_file_with_only_some_runs_of_a_sample_is_rejected():
    """A missing run stops the load instead of lowering TPM values."""
    run_to_sid = {"SRR1": 1, "SRR2": 1, "SRR3": 2}
    _check_all_runs_present({1: ["SRR1", "SRR2"]}, run_to_sid, "PRJNA1")
    with pytest.raises(ValueError, match="Run SRR2 is missing from the PRJNA1"):
        _check_all_runs_present({1: ["SRR1"]}, run_to_sid, "PRJNA1")
