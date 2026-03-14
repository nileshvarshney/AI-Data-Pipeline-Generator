"""multi llm compare mode persistence

Revision ID: 20260314_000010
Revises: 20260314_000009
Create Date: 2026-03-14 21:45:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20260314_000010"
down_revision: str | None = "20260314_000009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "pipeline_plan_comparison_sessions",
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("actor_user_id", sa.Uuid(), nullable=True),
        sa.Column("requirement_intake_id", sa.Uuid(), nullable=True),
        sa.Column("selected_final_plan_id", sa.Uuid(), nullable=True),
        sa.Column("requirement_text", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=40), nullable=False),
        sa.Column("metadata_json", sa.JSON(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["actor_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["requirement_intake_id"], ["pipeline_requirement_intakes.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["selected_final_plan_id"], ["pipeline_plans.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )

    op.add_column("pipeline_plans", sa.Column("comparison_session_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_pipeline_plans_comparison_session_id",
        "pipeline_plans",
        "pipeline_plan_comparison_sessions",
        ["comparison_session_id"],
        ["id"],
        ondelete="SET NULL",
    )

    op.create_table(
        "pipeline_plan_comparison_results",
        sa.Column("comparison_session_id", sa.Uuid(), nullable=False),
        sa.Column("pipeline_plan_id", sa.Uuid(), nullable=True),
        sa.Column("provider_config_id", sa.Uuid(), nullable=True),
        sa.Column("llm_model_id", sa.Uuid(), nullable=True),
        sa.Column("status", sa.String(length=40), nullable=False),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column("prompt_tokens", sa.Integer(), nullable=True),
        sa.Column("completion_tokens", sa.Integer(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("metadata_json", sa.JSON(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["comparison_session_id"], ["pipeline_plan_comparison_sessions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["pipeline_plan_id"], ["pipeline_plans.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["provider_config_id"], ["llm_provider_configs.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["llm_model_id"], ["llm_models.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("comparison_session_id", "pipeline_plan_id", name="uq_compare_session_plan"),
    )


def downgrade() -> None:
    op.drop_table("pipeline_plan_comparison_results")
    op.drop_constraint("fk_pipeline_plans_comparison_session_id", "pipeline_plans", type_="foreignkey")
    op.drop_column("pipeline_plans", "comparison_session_id")
    op.drop_table("pipeline_plan_comparison_sessions")
