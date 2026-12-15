"""widen run columns so one sample can list several sequencing runs

Revision ID: d4e5f6a7b8c9
Revises: c3d4e5f6a7b8
Create Date: 2026-12-15 00:00:00.000000

The sample table now holds one row per biological sample (BioSample) instead
of one row per SRA run. A sample sequenced in several runs lists all of its
run accessions and hashes, which no longer fit the single-run widths. Only
the column types change here: reload the data (python -m etl.load) to combine
the runs.
"""

# pylint: disable=no-member
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d4e5f6a7b8c9"
down_revision: Union[str, Sequence[str], None] = "c3d4e5f6a7b8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# (column, single-run width, nullable)
_RUN_COLUMNS = (
    ("run", 20, False),
    ("run_hash", 32, True),
    ("read_hash", 32, True),
)


def upgrade() -> None:
    """Widen the per-run columns to text."""
    for column, width, nullable in _RUN_COLUMNS:
        op.alter_column(
            "sample",
            column,
            existing_type=sa.VARCHAR(length=width),
            type_=sa.Text(),
            existing_nullable=nullable,
        )


def downgrade() -> None:
    """Restore the single-run widths (fails while combined samples are loaded)."""
    for column, width, nullable in _RUN_COLUMNS:
        op.alter_column(
            "sample",
            column,
            existing_type=sa.Text(),
            type_=sa.VARCHAR(length=width),
            existing_nullable=nullable,
        )
