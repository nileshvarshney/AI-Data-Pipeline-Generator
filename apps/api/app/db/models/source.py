from sqlalchemy import Boolean, Float, ForeignKey, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class SourceSystem(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "source_systems"
    __table_args__ = (UniqueConstraint("key", name="uq_source_system_key"),)

    key: Mapped[str] = mapped_column(String(80), nullable=False)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(String(255), nullable=True)
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    capabilities_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class SourceConnection(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "source_connections"
    __table_args__ = (
        UniqueConstraint("workspace_id", "name", name="uq_source_connection_workspace_name"),
    )

    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False)
    source_system_id: Mapped[str] = mapped_column(ForeignKey("source_systems.id", ondelete="RESTRICT"), nullable=False)
    created_by_user_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    secret_reference_id: Mapped[str | None] = mapped_column(
        ForeignKey("secret_references.id", ondelete="SET NULL"), nullable=True
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(String(255), nullable=True)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="pending")
    connection_config_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    last_tested_at: Mapped[str | None] = mapped_column(String(40), nullable=True)


class SourceSchema(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "source_schemas"
    __table_args__ = (
        UniqueConstraint("source_connection_id", "name", name="uq_source_schema_connection_name"),
    )

    source_connection_id: Mapped[str] = mapped_column(
        ForeignKey("source_connections.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    normalized_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    metadata_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class SourceTable(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "source_tables"
    __table_args__ = (
        UniqueConstraint("source_schema_id", "name", name="uq_source_table_schema_name"),
    )

    source_connection_id: Mapped[str] = mapped_column(
        ForeignKey("source_connections.id", ondelete="CASCADE"), nullable=False
    )
    source_schema_id: Mapped[str] = mapped_column(
        ForeignKey("source_schemas.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    normalized_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    row_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    metadata_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class SourceColumn(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "source_columns"
    __table_args__ = (
        UniqueConstraint("source_table_id", "name", name="uq_source_column_table_name"),
    )

    source_connection_id: Mapped[str] = mapped_column(
        ForeignKey("source_connections.id", ondelete="CASCADE"), nullable=False
    )
    source_table_id: Mapped[str] = mapped_column(
        ForeignKey("source_tables.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    normalized_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    data_type: Mapped[str | None] = mapped_column(String(120), nullable=True)
    is_nullable: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    ordinal_position: Mapped[int | None] = mapped_column(Integer, nullable=True)
    metadata_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class SourceProfile(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "source_profiles"
    __table_args__ = (
        UniqueConstraint("source_table_id", name="uq_source_profile_table"),
    )

    source_connection_id: Mapped[str] = mapped_column(
        ForeignKey("source_connections.id", ondelete="CASCADE"), nullable=False
    )
    source_table_id: Mapped[str] = mapped_column(
        ForeignKey("source_tables.id", ondelete="CASCADE"), nullable=False
    )
    profile_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class TableRelationship(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "table_relationships"
    __table_args__ = (
        UniqueConstraint(
            "source_connection_id",
            "from_source_table_id",
            "from_column_name",
            "to_source_table_id",
            "to_column_name",
            name="uq_table_relationship_identity",
        ),
    )

    source_connection_id: Mapped[str] = mapped_column(
        ForeignKey("source_connections.id", ondelete="CASCADE"), nullable=False
    )
    from_source_table_id: Mapped[str] = mapped_column(
        ForeignKey("source_tables.id", ondelete="CASCADE"), nullable=False
    )
    to_source_table_id: Mapped[str] = mapped_column(
        ForeignKey("source_tables.id", ondelete="CASCADE"), nullable=False
    )
    from_column_name: Mapped[str] = mapped_column(String(160), nullable=False)
    to_column_name: Mapped[str] = mapped_column(String(160), nullable=False)
    relationship_type: Mapped[str] = mapped_column(String(60), nullable=False, default="unknown")
    confidence_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    inference_method: Mapped[str | None] = mapped_column(String(80), nullable=True)
    rationale: Mapped[str | None] = mapped_column(Text, nullable=True)
    review_status: Mapped[str] = mapped_column(String(30), nullable=False, default="pending")
    reviewed_by_user_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reviewed_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    metadata_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
