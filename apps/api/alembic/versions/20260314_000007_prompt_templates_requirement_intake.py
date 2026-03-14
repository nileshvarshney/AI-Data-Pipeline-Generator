"""prompt template versioning and requirement intake foundation

Revision ID: 20260314_000007
Revises: 20260314_000006
Create Date: 2026-03-14 18:20:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20260314_000007"
down_revision: str | None = "20260314_000006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("prompt_templates", sa.Column("template_kind", sa.String(length=80), nullable=False, server_default="pipeline_planning"))
    op.add_column("prompt_templates", sa.Column("variables_schema_json", sa.JSON(), nullable=True))
    op.add_column("prompt_templates", sa.Column("changelog", sa.Text(), nullable=True))

    op.add_column("prompt_executions", sa.Column("prompt_template_version", sa.Integer(), nullable=True))
    op.add_column("prompt_executions", sa.Column("prompt_variables_json", sa.JSON(), nullable=True))
    op.add_column("prompt_executions", sa.Column("rendered_prompt_metadata_json", sa.JSON(), nullable=True))

    op.create_table(
        "pipeline_requirement_intakes",
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("actor_user_id", sa.Uuid(), nullable=True),
        sa.Column("project_name", sa.String(length=160), nullable=False),
        sa.Column("business_goal", sa.Text(), nullable=False),
        sa.Column("selected_source_connection_ids", sa.JSON(), nullable=False),
        sa.Column("selected_tables", sa.JSON(), nullable=False),
        sa.Column("target_platform", sa.String(length=80), nullable=False),
        sa.Column("design_pattern", sa.String(length=80), nullable=False),
        sa.Column("selected_provider_config_id", sa.Uuid(), nullable=True),
        sa.Column("selected_llm_model_id", sa.Uuid(), nullable=True),
        sa.Column("compare_llm_model_ids", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=40), nullable=False),
        sa.Column("metadata_json", sa.JSON(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["actor_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["selected_llm_model_id"], ["llm_models.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["selected_provider_config_id"], ["llm_provider_configs.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )

    op.execute("UPDATE prompt_templates SET template_kind = 'pipeline_planning' WHERE template_kind IS NULL")


def downgrade() -> None:
    op.drop_table("pipeline_requirement_intakes")

    op.drop_column("prompt_executions", "rendered_prompt_metadata_json")
    op.drop_column("prompt_executions", "prompt_variables_json")
    op.drop_column("prompt_executions", "prompt_template_version")

    op.drop_column("prompt_templates", "changelog")
    op.drop_column("prompt_templates", "variables_schema_json")
    op.drop_column("prompt_templates", "template_kind")
