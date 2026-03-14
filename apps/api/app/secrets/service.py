from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import SecretReference
from app.secrets.backends import DbEncryptedSecretBackend, EnvSecretBackend
from app.secrets.base import SecretManager


class DefaultSecretManager(SecretManager):
    def __init__(self) -> None:
        self.settings = get_settings()
        self.backends = {
            "db_encrypted": DbEncryptedSecretBackend(),
            "env": EnvSecretBackend(),
        }

    def _backend(self, backend_name: str):
        backend = self.backends.get(backend_name)
        if backend is None:
            raise ValueError(f"unknown_secret_backend:{backend_name}")
        return backend

    def create_secret_reference(
        self,
        db: Session,
        *,
        tenant_id: Any,
        workspace_id: Any | None,
        created_by_user_id: Any | None,
        name: str,
        secret_kind: str,
        secret_value: str | None,
        backend: str | None = None,
        external_key: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> SecretReference:
        backend_name = backend or self.settings.default_secret_backend
        if backend_name not in self.backends:
            raise ValueError("unsupported_secret_backend")

        if backend_name == "env" and not external_key:
            raise ValueError("env_backend_requires_external_key")
        if backend_name == "db_encrypted" and not secret_value:
            raise ValueError("db_encrypted_requires_secret_value")

        reference = SecretReference(
            tenant_id=UUID(str(tenant_id)),
            workspace_id=UUID(str(workspace_id)) if workspace_id else None,
            created_by_user_id=UUID(str(created_by_user_id)) if created_by_user_id else None,
            name=name,
            secret_kind=secret_kind,
            backend=backend_name,
            external_key=external_key,
            metadata_json=metadata or {},
        )
        db.add(reference)
        db.flush()

        if backend_name == "db_encrypted" and secret_value is not None:
            self._backend(backend_name).store_secret(db, reference, secret_value)

        return reference

    def resolve_secret(self, db: Session, reference_id: Any) -> str:
        reference = db.get(SecretReference, UUID(str(reference_id)))
        if reference is None:
            raise ValueError("secret_reference_not_found")
        return self._backend(reference.backend).retrieve_secret(db, reference)

    def resolve_secret_by_name(self, db: Session, *, tenant_id: Any, name: str) -> str:
        reference = db.scalar(
            select(SecretReference).where(
                SecretReference.tenant_id == UUID(str(tenant_id)),
                SecretReference.name == name,
            )
        )
        if reference is None:
            raise ValueError("secret_reference_not_found")
        return self._backend(reference.backend).retrieve_secret(db, reference)


secret_manager = DefaultSecretManager()
