from __future__ import annotations

import os
from uuid import UUID

from cryptography.fernet import Fernet
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import SecretReference, SecretValue
from app.secrets.base import SecretBackend


class DbEncryptedSecretBackend(SecretBackend):
    backend_name = "db_encrypted"

    def __init__(self) -> None:
        settings = get_settings()
        self._fernet = Fernet(settings.secret_encryption_key.encode("utf-8"))

    def store_secret(self, db: Session, reference: SecretReference, secret_value: str) -> None:
        encrypted = self._fernet.encrypt(secret_value.encode("utf-8")).decode("utf-8")
        existing = db.scalar(
            select(SecretValue).where(SecretValue.secret_reference_id == reference.id)
        )
        if existing is None:
            db.add(
                SecretValue(
                    secret_reference_id=reference.id,
                    encrypted_value=encrypted,
                    key_version="v1",
                )
            )
        else:
            existing.encrypted_value = encrypted
            existing.key_version = "v1"

    def retrieve_secret(self, db: Session, reference: SecretReference) -> str:
        value = db.scalar(
            select(SecretValue).where(SecretValue.secret_reference_id == reference.id)
        )
        if value is None:
            raise ValueError("secret_value_not_found")
        return self._fernet.decrypt(value.encrypted_value.encode("utf-8")).decode("utf-8")

    def delete_secret(self, db: Session, reference: SecretReference) -> None:
        value = db.scalar(
            select(SecretValue).where(SecretValue.secret_reference_id == reference.id)
        )
        if value is not None:
            db.delete(value)


class EnvSecretBackend(SecretBackend):
    backend_name = "env"

    def store_secret(self, db: Session, reference: SecretReference, secret_value: str) -> None:  # noqa: ARG002
        # Env-backed mode stores only a pointer to env var name.
        return None

    def retrieve_secret(self, db: Session, reference: SecretReference) -> str:  # noqa: ARG002
        env_key = reference.external_key
        if not env_key:
            raise ValueError("env_secret_key_missing")
        value = os.getenv(env_key)
        if value is None:
            raise ValueError("env_secret_not_found")
        return value

    def delete_secret(self, db: Session, reference: SecretReference) -> None:  # noqa: ARG002
        return None


def as_uuid(value: str | UUID | None) -> UUID | None:
    if value is None:
        return None
    if isinstance(value, UUID):
        return value
    return UUID(str(value))
