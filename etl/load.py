# ETL load step: reads staged files and inserts records into the database.

import csv
import logging
import os
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from psycopg2.extras import NumericRange, execute_values
from sqlalchemy import text

from db.connection import SessionLocal, get_engine
from db.models import Dataset, FastqFile, Gene, Run, Sample, SampleGene

load_dotenv()

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger(__name__)

_NUMERIC_NULLS = {"Not applicable", "", "Not provided"}

# How the metadata of a sample's runs is combined. _RUN_COLUMNS are stored per
# run, in the run and fastq_file tables. Any column not listed here describes
# the sample or its library, so it must be the same for every run.
_RUN_COLUMNS = ("run", "run_hash", "read_hash", "fastq_ftp", "fastq_md5")
_SUMMED_COLUMNS = ("bases", "spots", "size_mb")
_EARLIEST_COLUMNS = ("release_date", "load_date")

# Separates the files of one run in the fastq_ftp and fastq_md5 columns.
_FASTQ_SEPARATOR = ";"


def _staging_dir() -> Path:
    """Return the local staging directory."""
    return Path(os.getenv("STAGING_DIR", "staging"))


def _opt_str(val: str) -> str | None:
    """Return None for blank strings; preserve all other values as-is."""
    stripped = val.strip()
    return None if stripped == "" else stripped


def _opt_int(val: str) -> int | None:
    """Parse val as int, returning None for non-numeric sentinel values."""
    stripped = val.strip()
    if stripped in _NUMERIC_NULLS:
        return None
    return int(stripped)


def _opt_datetime(val: str) -> datetime | None:
    """Parse val as a datetime, returning None for sentinel values."""
    stripped = val.strip()
    if stripped in _NUMERIC_NULLS:
        return None
    return datetime.strptime(stripped, "%Y-%m-%d %H:%M:%S")


def _opt_numrange(lower_str: str, upper_str: str) -> Any:
    """Build a closed NumericRange from two strings, or None if either is a sentinel."""
    lower_stripped = lower_str.strip()
    upper_stripped = upper_str.strip()
    if lower_stripped in _NUMERIC_NULLS or upper_stripped in _NUMERIC_NULLS:
        return None
    lower = Decimal(lower_stripped)
    upper = Decimal(upper_stripped)
    return NumericRange(lower, upper, bounds="[]")  # type: ignore[arg-type]


def _read_sample_runs(metadata_dir: Path) -> list[list[dict[str, str]]]:
    """Read every *_transformed.tsv and group its rows (runs) by sample.

    A sample is one BioSample within one BioProject. A run without a BioSample
    is its own sample. Samples keep the file order; runs are sorted by
    accession.
    """
    samples: dict[tuple[str, str], list[dict[str, str]]] = {}
    for tsv_path in sorted(metadata_dir.glob("**/*_transformed.tsv")):
        log.info("Reading %s", tsv_path)
        with open(tsv_path, newline="", encoding="utf-8") as fh:
            for row in csv.DictReader(fh, delimiter="\t"):
                row["run"] = row["run"].strip()
                biosample = row["biosample"].strip()
                if biosample in _NUMERIC_NULLS:
                    biosample = row["run"]
                key = (row["bioproject"].strip(), biosample)
                samples.setdefault(key, []).append(row)
    return [sorted(runs, key=lambda row: row["run"]) for runs in samples.values()]


def _combine_runs(runs: list[dict[str, str]]) -> dict[str, str]:
    """Combine the metadata rows of one sample's runs into one sample row.

    The per-run columns (_RUN_COLUMNS) are left out; they go to the run and
    fastq_file tables. Raises ValueError if the runs disagree on a column that
    describes the sample or library (genotype, sex, experiment, ...), because
    such runs are not repeat sequencing of one library and must not be
    averaged.
    """
    combined = {
        column: value for column, value in runs[0].items() if column not in _RUN_COLUMNS
    }
    if len(runs) == 1:
        return combined

    for column in combined:
        values = [row[column].strip() for row in runs]
        known = [value for value in values if value not in _NUMERIC_NULLS]
        if column in _SUMMED_COLUMNS:
            # A total over only some of the runs would be wrong.
            complete = len(known) == len(values)
            combined[column] = str(sum(map(int, known))) if complete else ""
        elif column in _EARLIEST_COLUMNS:
            combined[column] = min(known, default="")
        elif column == "avg_length":
            weights = _run_weights(runs)
            combined[column] = (
                str(round(sum(int(row[column]) * weights[row["run"]] for row in runs)))
                if len(known) == len(values)
                else ""
            )
        elif len(set(values)) > 1:
            raise ValueError(
                f"Runs {', '.join(row['run'] for row in runs)} share BioSample"
                f" {runs[0]['biosample']} but differ in '{column}': {values}."
            )
    return combined


def _fastq_files(row: dict[str, str]) -> list[FastqFile]:
    """Return one FastqFile per file in a run's fastq_ftp and fastq_md5 cells.

    Raises ValueError if the two cells list a different number of files, since
    the checksums are matched to the files by position.
    """
    ftps = [part.strip() for part in row["fastq_ftp"].split(_FASTQ_SEPARATOR)]
    ftps = [ftp for ftp in ftps if ftp not in _NUMERIC_NULLS]
    md5_cell = row["fastq_md5"].strip()
    if md5_cell in _NUMERIC_NULLS:
        return [FastqFile(ftp=ftp, md5=None) for ftp in ftps]
    md5s = [part.strip() for part in md5_cell.split(_FASTQ_SEPARATOR)]
    if len(md5s) != len(ftps):
        raise ValueError(
            f"Run {row['run']} lists {len(ftps)} FASTQ files but"
            f" {len(md5s)} checksums."
        )
    return [
        FastqFile(ftp=ftp, md5=md5 if md5 not in _NUMERIC_NULLS else None)
        for ftp, md5 in zip(ftps, md5s)
    ]


def _run_weights(runs: list[dict[str, str]]) -> dict[str, float]:
    """Return each run's share of its sample's reads, for averaging TPM.

    Weighting by depth approximates the TPM of the runs' pooled reads. Runs
    count equally if any read count is missing.
    """
    spots = [_opt_int(row["spots"]) or 0 for row in runs]
    if not all(spots):
        spots = [1] * len(runs)
    return {row["run"]: n / sum(spots) for row, n in zip(runs, spots)}


def reset_database() -> None:
    """Truncate all application tables and reset their ID sequences.

    Uses TRUNCATE ... RESTART IDENTITY CASCADE so all six tables are cleared
    in dependency order automatically and every autoincrement sequence restarts
    at 1. Call this once at the start of a full reload run.
    """
    log.warning("Resetting database — all existing rows will be deleted.")
    with get_engine().begin() as conn:
        conn.execute(
            text(
                "TRUNCATE dataset, gene, sample, run, fastq_file, sample_gene"
                " RESTART IDENTITY CASCADE"
            )
        )
    log.info("Database reset complete.")


def load_datasets(staging: Path | None = None) -> int:
    """Load bioproject accessions from geo_datasets.csv into the dataset table.

    Rows already present (by bioproject) are skipped so the function is safe
    to run more than once.  Returns the count of newly inserted rows.
    """
    if staging is None:
        staging = _staging_dir()

    csv_path = staging / "geo_datasets.csv"
    if not csv_path.exists():
        raise FileNotFoundError(
            f"geo_datasets.csv not found at {csv_path}. Run etl/download.py first."
        )

    with open(csv_path, newline="", encoding="utf-8") as fh:
        reader = csv.reader(fh)
        bioprojects = [row[0].strip() for row in reader if row and row[0].strip()]

    session = SessionLocal()
    inserted = 0
    try:
        existing = {bp for (bp,) in session.query(Dataset.bioproject).all()}
        for bioproject in bioprojects:
            if bioproject not in existing:
                session.add(Dataset(bioproject=bioproject))
                inserted += 1
        session.commit()
        log.info(
            "Loaded %d new dataset rows (skipped %d already present).",
            inserted,
            len(bioprojects) - inserted,
        )
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()

    return inserted


def load_samples(staging: Path | None = None) -> int:
    """Load sample metadata from transformed-metadata TSV files into the sample table.

    Scans staging/transformed-metadata/ for *_transformed.tsv files (one row per
    run), combines the runs of each BioSample into one sample row, looks up its
    dataset_id by bioproject, and inserts samples whose runs are not already
    present, with one run row per run and one fastq_file row per FASTQ file.
    Returns the total count of newly inserted sample rows.
    """
    if staging is None:
        staging = _staging_dir()

    metadata_dir = staging / "transformed-metadata"
    if not metadata_dir.exists():
        raise FileNotFoundError(
            f"transformed-metadata directory not found at {metadata_dir}. "
            "Run etl/download.py first."
        )

    samples = _read_sample_runs(metadata_dir)
    if not samples:
        log.warning("No runs in *_transformed.tsv files under %s.", metadata_dir)
        return 0

    session = SessionLocal()
    inserted = 0
    skipped = 0
    try:
        bioproject_to_id = {
            bp: did for bp, did in session.query(Dataset.bioproject, Dataset.id).all()
        }
        existing_runs = {run for (run,) in session.query(Run.run).all()}
        multi_run = 0

        for runs in samples:
            accessions = [run_row["run"] for run_row in runs]
            if existing_runs.intersection(accessions):
                skipped += 1
                continue

            row = _combine_runs(runs)
            bioproject = row["bioproject"].strip()
            dataset_id = bioproject_to_id.get(bioproject)
            if dataset_id is None:
                log.warning(
                    "Skipping sample %s — bioproject %s not in dataset table.",
                    ", ".join(accessions),
                    bioproject,
                )
                skipped += 1
                continue

            session.add(
                Sample(
                    dataset_id=dataset_id,
                    biosample=_opt_str(row["biosample"]),
                    sample_name=_opt_str(row["sample_name"]),
                    experiment=_opt_str(row["experiment"]),
                    sra_study=_opt_str(row["sra_study"]),
                    submission=_opt_str(row["submission"]),
                    release_date=_opt_datetime(row["release_date"]),
                    load_date=_opt_datetime(row["load_date"]),
                    bases=_opt_int(row["bases"]),
                    spots=_opt_int(row["spots"]),
                    avg_length=_opt_int(row["avg_length"]),
                    size_mb=_opt_int(row["size_mb"]),
                    library_layout=_opt_str(row["library_layout"]),
                    platform=_opt_str(row["platform"]),
                    model=_opt_str(row["model"]),
                    tax_id=_opt_int(row["tax_id"]),
                    scientific_name=_opt_str(row["scientific_name"]),
                    source_name=_opt_str(row["source_name"]),
                    sample_type=_opt_str(row["sample_type"]),
                    underlying_variant=_opt_str(row["underlying_variant"]),
                    genotype=_opt_str(row["genotype"]),
                    strain=_opt_str(row["strain"]),
                    strain_raw=_opt_str(row["strain_raw"]),
                    tissue=_opt_str(row["tissue"]),
                    age_raw=_opt_str(row["age_raw"]),
                    age_range=_opt_numrange(
                        row["age_range_lower"], row["age_range_upper"]
                    ),
                    sex=_opt_str(row["sex"]),
                    treatment=_opt_str(row["treatment"]),
                    treatment_group=_opt_str(row["treatment_group"]),
                    runs=[
                        Run(
                            run=run_row["run"],
                            run_hash=_opt_str(run_row["run_hash"]),
                            read_hash=_opt_str(run_row["read_hash"]),
                            fastq_files=_fastq_files(run_row),
                        )
                        for run_row in runs
                    ],
                )
            )
            existing_runs.update(accessions)
            inserted += 1
            multi_run += len(runs) > 1

        session.commit()
        log.info(
            "Loaded %d sample rows (%d combined from several runs); skipped %d"
            " (already present or no dataset match).",
            inserted,
            multi_run,
            skipped,
        )
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()

    return inserted


_TPM_BATCH_SIZE = 10_000
_TPM_INSERT_SQL = (
    "INSERT INTO sample_gene (sample_id, gene_id, tpm)"
    " VALUES %s ON CONFLICT (sample_id, gene_id) DO NOTHING"
)


def load_genes(staging: Path | None = None) -> int:
    """Load gene identifiers from all TPM files into the gene table.

    Datasets come from more than one species (human ENSG and mouse ENSMUSG
    annotations), so every TPM file is read and gene IDs are de-duplicated.
    The first gene_name seen for a gene_id is kept. Rows already present (by
    gene_id string) are skipped. Returns the count of newly inserted rows.
    """
    if staging is None:
        staging = _staging_dir()

    tpm_dir = staging / "tpm"
    tpm_files = sorted(tpm_dir.glob("*/salmon.merged.gene_tpm.tsv"))
    if not tpm_files:
        raise FileNotFoundError(
            f"No salmon.merged.gene_tpm.tsv files found under {tpm_dir}. "
            "Run etl/download.py first."
        )

    genes: dict[str, str | None] = {}
    for tpm_file in tpm_files:
        with open(tpm_file, newline="", encoding="utf-8") as fh:
            reader = csv.DictReader(fh, delimiter="\t")
            for row in reader:
                gene_id = row["gene_id"].strip()
                if gene_id not in genes:
                    genes[gene_id] = row["gene_name"].strip() or None

    session = SessionLocal()
    inserted = 0
    try:
        existing = {gid for (gid,) in session.query(Gene.gene_id).all()}
        new_genes = [
            {"gene_id": gid, "gene_name": gname}
            for gid, gname in genes.items()
            if gid not in existing
        ]
        if new_genes:
            session.bulk_insert_mappings(Gene, new_genes)  # type: ignore[arg-type]
            session.commit()
            inserted = len(new_genes)
        log.info(
            "Loaded %d new gene rows (skipped %d already present).",
            inserted,
            len(genes) - inserted,
        )
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()

    return inserted


def _check_all_runs_present(
    sid_to_cols: dict[int, list[str]], run_to_sid: dict[str, int], bioproject: str
) -> None:
    """Raise ValueError if a TPM file has only some of a sample's runs.

    The weights of a sample's runs add up to 1, so a missing run would
    silently lower every TPM value of that sample.
    """
    for run, sid in run_to_sid.items():
        if sid in sid_to_cols and run not in sid_to_cols[sid]:
            raise ValueError(
                f"Run {run} is missing from the {bioproject} TPM file, but other"
                f" runs of the same sample are present: {sid_to_cols[sid]}."
            )


def load_tpm(staging: Path | None = None) -> int:
    """Load TPM expression values from salmon.merged.gene_tpm.tsv files.

    Each file has columns gene_id, gene_name, then one column per SRR run ID.
    Sample IDs are resolved via the run table; gene IDs via the gene table.
    A sample with several runs gets their mean TPM, weighted by read depth.
    Rows are bulk-inserted via psycopg2 execute_values for performance. Any
    sample that already has rows in sample_gene is skipped. Returns the
    total count of rows inserted across all files.
    """
    if staging is None:
        staging = _staging_dir()

    tpm_dir = staging / "tpm"
    if not tpm_dir.exists():
        raise FileNotFoundError(
            f"TPM directory not found at {tpm_dir}. Run etl/download.py first."
        )

    tpm_files = sorted(tpm_dir.glob("*/salmon.merged.gene_tpm.tsv"))
    if not tpm_files:
        log.warning("No TPM files found under %s.", tpm_dir)
        return 0

    session = SessionLocal()
    try:
        run_to_sid: dict[str, int] = dict(
            session.query(Run.run, Run.sample_id).all()  # type: ignore[arg-type]
        )
        gene_str_to_id: dict[str, int] = {
            gid: dbid for gid, dbid in session.query(Gene.gene_id, Gene.id).all()
        }
        if not gene_str_to_id:
            raise RuntimeError(
                "Gene table is empty. Run load_genes() before load_tpm()."
            )
        loaded_sids: set[int] = {
            sid for (sid,) in session.query(SampleGene.sample_id).distinct().all()
        }
    finally:
        session.close()

    run_weights: dict[str, float] = {}
    for runs in _read_sample_runs(staging / "transformed-metadata"):
        run_weights.update(_run_weights(runs))

    conn = get_engine().raw_connection()
    total_inserted = 0
    try:
        for tpm_file in tpm_files:
            bioproject = tpm_file.parent.name
            log.info("Loading TPM from %s", bioproject)

            with open(tpm_file, newline="", encoding="utf-8") as fh:
                reader = csv.DictReader(fh, delimiter="\t")
                run_cols = [
                    c
                    for c in (reader.fieldnames or [])
                    if c not in ("gene_id", "gene_name")
                ]
                sid_to_cols: dict[int, list[str]] = {}
                for run in run_cols:
                    sid = run_to_sid.get(run)
                    if sid is None:
                        log.warning(
                            "Run %s (%s) not in sample table; skipping.",
                            run,
                            bioproject,
                        )
                    elif sid in loaded_sids:
                        log.info("Run %s already loaded; skipping.", run)
                    else:
                        sid_to_cols.setdefault(sid, []).append(run)

                _check_all_runs_present(sid_to_cols, run_to_sid, bioproject)

                if not sid_to_cols:
                    log.info("No new samples in %s; skipping.", bioproject)
                    continue

                batch: list[tuple[int, int, float]] = []
                skipped_genes = 0
                cur = conn.cursor()
                try:
                    for row in reader:
                        gene_db_id = gene_str_to_id.get(row["gene_id"].strip())
                        if gene_db_id is None:
                            skipped_genes += 1
                            continue
                        for sid, runs_of_sample in sid_to_cols.items():
                            tpm = sum(
                                float(row.get(run) or "0") * run_weights[run]
                                for run in runs_of_sample
                            )
                            batch.append((sid, gene_db_id, tpm))
                            if len(batch) >= _TPM_BATCH_SIZE:
                                execute_values(cur, _TPM_INSERT_SQL, batch)
                                total_inserted += len(batch)
                                batch = []
                    if batch:
                        execute_values(cur, _TPM_INSERT_SQL, batch)
                        total_inserted += len(batch)
                finally:
                    cur.close()

                conn.commit()
                if skipped_genes:
                    log.warning(
                        "%d gene rows in %s not in gene table; skipped.",
                        skipped_genes,
                        bioproject,
                    )
                loaded_sids.update(sid_to_cols)
                log.info(
                    "Loaded TPM for %d samples from %s.",
                    len(sid_to_cols),
                    bioproject,
                )
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    log.info("Loaded %d total TPM rows.", total_inserted)
    return total_inserted


if __name__ == "__main__":
    reset_database()
    load_datasets()
    load_samples()
    load_genes()
    load_tpm()
