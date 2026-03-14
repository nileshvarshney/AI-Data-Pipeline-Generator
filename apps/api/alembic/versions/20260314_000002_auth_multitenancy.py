"""auth and multi-tenant workspace foundation

Revision ID: 20260314_000002
Revises: 20260314_000001
Create Date: 2026-03-14 09:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20260314_000002"
down_revision: str | None = "20260314_000001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "tenants",
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name"),
    )

    op.create_table(
        "roles",
        sa.Column("key", sa.String(length=100), nullable=False),
        sa.Column("display_name", sa.String(length=100), nullable=False),
        sa.Column("is_system", sa.Boolean(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("key"),
    )

    op.create_table(
        "permissions",
        sa.Column("key", sa.String(length=120), nullable=False),
        sa.Column("description", sa.String(length=255), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("key"),
    )

    op.create_table(
        "workspaces",
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("slug", sa.String(length=255), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("slug"),
        sa.UniqueConstraint("tenant_id", "name", name="uq_workspace_tenant_name"),
    )

    op.create_table(
        "users",
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("full_name", sa.String(length=255), nullable=True),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("email"),
    )

    op.create_table(
        "role_permissions",
        sa.Column("role_id", sa.Uuid(), nullable=False),
        sa.Column("permission_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["permission_id"], ["permissions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["role_id"], ["roles.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("role_id", "permission_id", name="uq_role_permission"),
    )

    op.create_table(
        "user_workspace_roles",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("role_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["role_id"], ["roles.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "workspace_id", name="uq_user_workspace_role"),
    )

    op.create_table(
        "revoked_tokens",
        sa.Column("jti", sa.String(length=64), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("jti"),
    )

    # Seed default permissions.
    op.execute(
        sa.text(
            """
            INSERT INTO permissions (id, key, description, created_at, updated_at)
            VALUES
                ('00000000-0000-0000-0000-000000000101', 'workspace.read', 'Read workspace metadata', now(), now()),
                ('00000000-0000-0000-0000-000000000102', 'workspace.manage', 'Manage workspace settings', now(), now()),
                ('00000000-0000-0000-0000-000000000103', 'pipeline.read', 'Read pipelines and runs', now(), now()),
                ('00000000-0000-0000-0000-000000000104', 'pipeline.write', 'Create and update pipelines', now(), now()),
                ('00000000-0000-0000-0000-000000000105', 'auth.manage', 'Manage users and roles', now(), now())
            """
        )
    )

    # Seed default roles.
    op.execute(
        sa.text(
            """
            INSERT INTO roles (id, key, display_name, is_system, created_at, updated_at)
            VALUES
                ('00000000-0000-0000-0000-000000000201', 'admin', 'Admin', true, now(), now()),
                ('00000000-0000-0000-0000-000000000202', 'architect', 'Architect', true, now(), now()),
                ('00000000-0000-0000-0000-000000000203', 'engineer', 'Engineer', true, now(), now()),
                ('00000000-0000-0000-0000-000000000204', 'viewer', 'Viewer', true, now(), now())
            """
        )
    )

    # Seed role-permission mappings.
    op.execute(
        sa.text(
            """
            INSERT INTO role_permissions (id, role_id, permission_id, created_at, updated_at)
            VALUES
                ('00000000-0000-0000-0000-000000000301', '00000000-0000-0000-0000-000000000201', '00000000-0000-0000-0000-000000000101', now(), now()),
                ('00000000-0000-0000-0000-000000000302', '00000000-0000-0000-0000-000000000201', '00000000-0000-0000-0000-000000000102', now(), now()),
                ('00000000-0000-0000-0000-000000000303', '00000000-0000-0000-0000-000000000201', '00000000-0000-0000-0000-000000000103', now(), now()),
                ('00000000-0000-0000-0000-000000000304', '00000000-0000-0000-0000-000000000201', '00000000-0000-0000-0000-000000000104', now(), now()),
                ('00000000-0000-0000-0000-000000000305', '00000000-0000-0000-0000-000000000201', '00000000-0000-0000-0000-000000000105', now(), now()),

                ('00000000-0000-0000-0000-000000000306', '00000000-0000-0000-0000-000000000202', '00000000-0000-0000-0000-000000000101', now(), now()),
                ('00000000-0000-0000-0000-000000000307', '00000000-0000-0000-0000-000000000202', '00000000-0000-0000-0000-000000000103', now(), now()),
                ('00000000-0000-0000-0000-000000000308', '00000000-0000-0000-0000-000000000202', '00000000-0000-0000-0000-000000000104', now(), now()),

                ('00000000-0000-0000-0000-000000000309', '00000000-0000-0000-0000-000000000203', '00000000-0000-0000-0000-000000000101', now(), now()),
                ('00000000-0000-0000-0000-000000000310', '00000000-0000-0000-0000-000000000203', '00000000-0000-0000-0000-000000000103', now(), now()),
                ('00000000-0000-0000-0000-000000000311', '00000000-0000-0000-0000-000000000203', '00000000-0000-0000-0000-000000000104', now(), now()),

                ('00000000-0000-0000-0000-000000000312', '00000000-0000-0000-0000-000000000204', '00000000-0000-0000-0000-000000000101', now(), now()),
                ('00000000-0000-0000-0000-000000000313', '00000000-0000-0000-0000-000000000204', '00000000-0000-0000-0000-000000000103', now(), now())
            """
        )
    )


def downgrade() -> None:
    op.drop_table("revoked_tokens")
    op.drop_table("user_workspace_roles")
    op.drop_table("role_permissions")
    op.drop_table("users")
    op.drop_table("workspaces")
    op.drop_table("permissions")
    op.drop_table("roles")
    op.drop_table("tenants")
