from sqlalchemy import Boolean, ForeignKey, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.mixins import TimestampMixin, UUIDPrimaryKeyMixin


class SecretReference(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "secret_references"
    __table_args__ = (
        UniqueConstraint("tenant_id", "name", name="uq_secret_reference_name"),
    )

    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    workspace_id: Mapped[str | None] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=True
    )
    created_by_user_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    secret_kind: Mapped[str] = mapped_column(String(80), nullable=False)
    backend: Mapped[str] = mapped_column(String(30), nullable=False)
    external_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    metadata_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class SecretValue(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "secret_values"
    __table_args__ = (UniqueConstraint("secret_reference_id", name="uq_secret_value_reference"),)

    secret_reference_id: Mapped[str] = mapped_column(
        ForeignKey("secret_references.id", ondelete="CASCADE"), nullable=False
    )
    encrypted_value: Mapped[str] = mapped_column(Text, nullable=False)
    key_version: Mapped[str] = mapped_column(String(50), nullable=False, default="v1")


class ProviderCredential(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "provider_credentials"
    __table_args__ = (UniqueConstraint("workspace_id", "provider_key", name="uq_provider_credential"),)

    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    workspace_id: Mapped[str] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    provider_key: Mapped[str] = mapped_column(String(80), nullable=False)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    secret_reference_id: Mapped[str] = mapped_column(
        ForeignKey("secret_references.id", ondelete="RESTRICT"), nullable=False
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class SourceCredential(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "source_credentials"
    __table_args__ = (UniqueConstraint("workspace_id", "name", name="uq_source_credential"),)

    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    workspace_id: Mapped[str] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    source_type: Mapped[str] = mapped_column(String(80), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    config_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    secret_reference_id: Mapped[str] = mapped_column(
        ForeignKey("secret_references.id", ondelete="RESTRICT"), nullable=False
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
