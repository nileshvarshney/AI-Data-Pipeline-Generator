from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from sqlalchemy.orm import Session

from app.db.models import SecretReference


class SecretBackend(ABC):
    backend_name: str

    @abstractmethod
    def store_secret(self, db: Session, reference: SecretReference, secret_value: str) -> None:
        raise NotImplementedError

    @abstractmethod
    def retrieve_secret(self, db: Session, reference: SecretReference) -> str:
        raise NotImplementedError

    @abstractmethod
    def delete_secret(self, db: Session, reference: SecretReference) -> None:
        raise NotImplementedError


class SecretManager(ABC):
    @abstractmethod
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
        raise NotImplementedError

    @abstractmethod
    def resolve_secret(self, db: Session, reference_id: Any) -> str:
        raise NotImplementedError
