"""index lower(gene_name) for gene search

Revision ID: c3d4e5f6a7b8
Revises: b2c3d4e5f6a7
Create Date: 2026-12-09 00:00:00.000000

The Analysis page's gene search matches a typed prefix case-insensitively.
Without an index Postgres read the whole gene table (about 157,000 rows)
for every matching sample, taking about 2 seconds per keystroke. A btree on
lower(gene_name) with text_pattern_ops serves both "= 'pkd2'" and
"LIKE 'pkd2%'" without needing the pg_trgm extension.
"""

# pylint: disable=no-member
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c3d4e5f6a7b8"
down_revision: Union[str, Sequence[str], None] = "b2c3d4e5f6a7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create the lower(gene_name) prefix-search index."""
    op.create_index(
        "ix_gene_gene_name_lower",
        "gene",
        [sa.text("lower(gene_name) text_pattern_ops")],
    )


def downgrade() -> None:
    """Drop the lower(gene_name) prefix-search index."""
    op.drop_index("ix_gene_gene_name_lower", table_name="gene")
