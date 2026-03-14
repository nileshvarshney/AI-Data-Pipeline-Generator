"""schema intelligence relationship review fields

Revision ID: 20260314_000008
Revises: 20260314_000007
Create Date: 2026-03-14 20:15:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20260314_000008"
down_revision: str | None = "20260314_000007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("table_relationships", sa.Column("inference_method", sa.String(length=80), nullable=True))
    op.add_column("table_relationships", sa.Column("rationale", sa.Text(), nullable=True))
    op.add_column("table_relationships", sa.Column("review_status", sa.String(length=30), nullable=False, server_default="pending"))
    op.add_column("table_relationships", sa.Column("reviewed_by_user_id", sa.Uuid(), nullable=True))
    op.add_column("table_relationships", sa.Column("reviewed_at", sa.String(length=40), nullable=True))
    op.create_foreign_key(
        "fk_table_relationships_reviewed_by_user_id_users",
        "table_relationships",
        "users",
        ["reviewed_by_user_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint("fk_table_relationships_reviewed_by_user_id_users", "table_relationships", type_="foreignkey")
    op.drop_column("table_relationships", "reviewed_at")
    op.drop_column("table_relationships", "reviewed_by_user_id")
    op.drop_column("table_relationships", "review_status")
    op.drop_column("table_relationships", "rationale")
    op.drop_column("table_relationships", "inference_method")
