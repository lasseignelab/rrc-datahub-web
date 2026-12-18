"""create run and fastq_file tables so each cell holds one value

Revision ID: e5f6a7b8c9d0
Revises: c3d4e5f6a7b8
Create Date: 2026-12-18 00:00:00.000000

The sample table now holds one row per biological sample (BioSample). A sample
sequenced in several SRA runs has one row per run in ``run``, and each FASTQ
file of a run has one row in ``fastq_file``. Before, ``sample.fastq_ftp`` and
``sample.fastq_md5`` listed every file of a run in one cell, separated by ";".

Existing rows are moved: each sample row (one per run until now) gets one
``run`` row and one ``fastq_file`` row per file. Reload the data
(python -m etl.load) to combine the runs of each sample.
"""

# pylint: disable=no-member
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e5f6a7b8c9d0"
down_revision: Union[str, Sequence[str], None] = "c3d4e5f6a7b8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Separator of the files in the old sample.fastq_ftp and sample.fastq_md5.
_FILE_SEPARATOR = ";"


def upgrade() -> None:
    """Create run and fastq_file, move the run data and drop it from sample."""
    op.create_table(
        "run",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("sample_id", sa.Integer(), nullable=False),
        sa.Column("run", sa.String(length=20), nullable=False),
        sa.Column("run_hash", sa.String(length=32), nullable=True),
        sa.Column("read_hash", sa.String(length=32), nullable=True),
        sa.ForeignKeyConstraint(["sample_id"], ["sample.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("run"),
    )
    op.create_index("ix_run_sample_id", "run", ["sample_id"])
    op.create_table(
        "fastq_file",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("run_id", sa.Integer(), nullable=False),
        sa.Column("ftp", sa.Text(), nullable=False),
        sa.Column("md5", sa.String(length=32), nullable=True),
        sa.ForeignKeyConstraint(["run_id"], ["run.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("ftp"),
    )
    op.create_index("ix_fastq_file_run_id", "fastq_file", ["run_id"])

    op.execute(
        "INSERT INTO run (sample_id, run, run_hash, read_hash)"
        " SELECT id, run, run_hash, read_hash FROM sample ORDER BY id"
    )
    # Files and checksums are paired by position; ORDINALITY keeps the order.
    op.execute(
        f"""
        INSERT INTO fastq_file (run_id, ftp, md5)
        SELECT run.id, file.ftp, NULLIF(file.md5, '')
        FROM sample
        JOIN run ON run.sample_id = sample.id
        CROSS JOIN LATERAL unnest(
            string_to_array(sample.fastq_ftp, '{_FILE_SEPARATOR}'),
            string_to_array(COALESCE(sample.fastq_md5, ''), '{_FILE_SEPARATOR}')
        ) WITH ORDINALITY AS file(ftp, md5, position)
        WHERE file.ftp IS NOT NULL AND file.ftp <> ''
        ORDER BY run.id, file.position
        """
    )

    for column in ("run", "fastq_ftp", "fastq_md5", "run_hash", "read_hash"):
        op.drop_column("sample", column)


def downgrade() -> None:
    """Move the run data back into sample (fails if a sample has several runs)."""
    connection = op.get_bind()
    combined = connection.execute(
        sa.text(
            "SELECT count(*) FROM"
            " (SELECT sample_id FROM run GROUP BY sample_id HAVING count(*) > 1) s"
        )
    ).scalar_one()
    if combined:
        raise RuntimeError(
            f"{combined} samples have several runs, which the old sample table"
            " cannot hold. Clear the tables first: python -c 'from etl.load"
            " import reset_database; reset_database()'"
        )

    op.add_column("sample", sa.Column("run", sa.String(length=20), nullable=True))
    op.add_column("sample", sa.Column("fastq_ftp", sa.Text(), nullable=True))
    op.add_column("sample", sa.Column("fastq_md5", sa.Text(), nullable=True))
    op.add_column(
        "sample", sa.Column("run_hash", sa.String(length=32), nullable=True)
    )
    op.add_column(
        "sample", sa.Column("read_hash", sa.String(length=32), nullable=True)
    )
    op.execute(
        f"""
        UPDATE sample SET
            run = run.run,
            run_hash = run.run_hash,
            read_hash = run.read_hash,
            fastq_ftp = files.ftp,
            fastq_md5 = files.md5
        FROM run
        LEFT JOIN (
            SELECT run_id,
                   string_agg(ftp, '{_FILE_SEPARATOR}' ORDER BY id) AS ftp,
                   string_agg(COALESCE(md5, ''), '{_FILE_SEPARATOR}' ORDER BY id)
                       AS md5
            FROM fastq_file GROUP BY run_id
        ) files ON files.run_id = run.id
        WHERE run.sample_id = sample.id
        """
    )
    op.alter_column("sample", "run", existing_type=sa.String(20), nullable=False)
    op.create_unique_constraint("sample_run_key", "sample", ["run"])

    op.drop_index("ix_fastq_file_run_id", table_name="fastq_file")
    op.drop_table("fastq_file")
    op.drop_index("ix_run_sample_id", table_name="run")
    op.drop_table("run")
