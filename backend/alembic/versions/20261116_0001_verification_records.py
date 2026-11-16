"""verification records

Revision ID: 20261116_0001
Revises:
Create Date: 2026-11-16
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261116_0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "verification_records",
        sa.Column("id", sa.String(length=32), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("policy_no", sa.String(length=200), nullable=False),
        sa.Column("prt_no", sa.String(length=200), nullable=False),
        sa.Column("product_name", sa.String(length=200), nullable=False),
        sa.Column("applicant_name", sa.String(length=200), nullable=False),
        sa.Column("mode", sa.String(length=32), nullable=False),
        sa.Column("xml_file_name", sa.String(length=200), nullable=False),
        sa.Column("old_pdf_file_name", sa.String(length=200), nullable=False),
        sa.Column("old_pdf_page_count", sa.Integer(), nullable=False),
        sa.Column("new_pdf_file_name", sa.String(length=200), nullable=False),
        sa.Column("new_pdf_page_count", sa.Integer(), nullable=False),
        sa.Column("verdict", sa.String(length=32), nullable=False),
        sa.Column("reviewer", sa.String(length=200), nullable=False),
        sa.Column("notes", sa.Text(), nullable=False),
        sa.Column("stats", sa.JSON(), nullable=False),
        sa.Column("vision_models_used", sa.JSON(), nullable=False),
        sa.Column("checks_snapshot", sa.JSON(), nullable=False),
        sa.Column("top_diffs_summary", sa.JSON(), nullable=False),
    )
    op.create_index("ix_verification_records_policy_no", "verification_records", ["policy_no"])
    op.create_index("ix_verification_records_verdict", "verification_records", ["verdict"])


def downgrade() -> None:
    op.drop_index("ix_verification_records_verdict", table_name="verification_records")
    op.drop_index("ix_verification_records_policy_no", table_name="verification_records")
    op.drop_table("verification_records")
