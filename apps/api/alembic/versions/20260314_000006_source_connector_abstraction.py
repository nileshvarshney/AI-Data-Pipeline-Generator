"""source connector abstraction foundation

Revision ID: 20260314_000006
Revises: 20260314_000005
Create Date: 2026-03-14 16:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20260314_000006"
down_revision: str | None = "20260314_000005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "source_systems",
        sa.Column("key", sa.String(length=80), nullable=False),
        sa.Column("display_name", sa.String(length=120), nullable=False),
        sa.Column("description", sa.String(length=255), nullable=True),
        sa.Column("is_enabled", sa.Boolean(), nullable=False),
        sa.Column("capabilities_json", sa.JSON(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("key", name="uq_source_system_key"),
    )

    op.create_table(
        "source_connections",
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("source_system_id", sa.Uuid(), nullable=False),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("secret_reference_id", sa.Uuid(), nullable=True),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("description", sa.String(length=255), nullable=True),
        sa.Column("status", sa.String(length=40), nullable=False),
        sa.Column("connection_config_json", sa.JSON(), nullable=True),
        sa.Column("last_tested_at", sa.String(length=40), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["secret_reference_id"], ["secret_references.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["source_system_id"], ["source_systems.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("workspace_id", "name", name="uq_source_connection_workspace_name"),
    )

    op.create_table(
        "source_schemas",
        sa.Column("source_connection_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("normalized_name", sa.String(length=160), nullable=True),
        sa.Column("metadata_json", sa.JSON(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["source_connection_id"], ["source_connections.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("source_connection_id", "name", name="uq_source_schema_connection_name"),
    )

    op.create_table(
        "source_tables",
        sa.Column("source_connection_id", sa.Uuid(), nullable=False),
        sa.Column("source_schema_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("normalized_name", sa.String(length=160), nullable=True),
        sa.Column("row_count", sa.Integer(), nullable=True),
        sa.Column("metadata_json", sa.JSON(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["source_connection_id"], ["source_connections.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["source_schema_id"], ["source_schemas.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("source_schema_id", "name", name="uq_source_table_schema_name"),
    )

    op.create_table(
        "source_columns",
        sa.Column("source_connection_id", sa.Uuid(), nullable=False),
        sa.Column("source_table_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("normalized_name", sa.String(length=160), nullable=True),
        sa.Column("data_type", sa.String(length=120), nullable=True),
        sa.Column("is_nullable", sa.Boolean(), nullable=False),
        sa.Column("ordinal_position", sa.Integer(), nullable=True),
        sa.Column("metadata_json", sa.JSON(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["source_connection_id"], ["source_connections.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["source_table_id"], ["source_tables.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("source_table_id", "name", name="uq_source_column_table_name"),
    )

    op.create_table(
        "source_profiles",
        sa.Column("source_connection_id", sa.Uuid(), nullable=False),
        sa.Column("source_table_id", sa.Uuid(), nullable=False),
        sa.Column("profile_json", sa.JSON(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["source_connection_id"], ["source_connections.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["source_table_id"], ["source_tables.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("source_table_id", name="uq_source_profile_table"),
    )

    op.create_table(
        "table_relationships",
        sa.Column("source_connection_id", sa.Uuid(), nullable=False),
        sa.Column("from_source_table_id", sa.Uuid(), nullable=False),
        sa.Column("to_source_table_id", sa.Uuid(), nullable=False),
        sa.Column("from_column_name", sa.String(length=160), nullable=False),
        sa.Column("to_column_name", sa.String(length=160), nullable=False),
        sa.Column("relationship_type", sa.String(length=60), nullable=False),
        sa.Column("confidence_score", sa.Float(), nullable=True),
        sa.Column("metadata_json", sa.JSON(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["from_source_table_id"], ["source_tables.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["source_connection_id"], ["source_connections.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["to_source_table_id"], ["source_tables.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "source_connection_id",
            "from_source_table_id",
            "from_column_name",
            "to_source_table_id",
            "to_column_name",
            name="uq_table_relationship_identity",
        ),
    )


def downgrade() -> None:
    op.drop_table("table_relationships")
    op.drop_table("source_profiles")
    op.drop_table("source_columns")
    op.drop_table("source_tables")
    op.drop_table("source_schemas")
    op.drop_table("source_connections")
    op.drop_table("source_systems")
