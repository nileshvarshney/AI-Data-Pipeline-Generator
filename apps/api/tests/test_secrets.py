from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.redaction import REDACTED, redact_mapping
from app.db.models import SecretValue, Tenant, User, Workspace
from app.secrets.service import secret_manager


def test_db_encrypted_secret_storage_and_retrieval(db_session: Session) -> None:
    tenant = Tenant(name="Secret Tenant")
    db_session.add(tenant)
    db_session.flush()

    workspace = Workspace(tenant_id=tenant.id, name="Secret Workspace", slug="secret-workspace")
    user = User(
        tenant_id=tenant.id,
        email="secret-user@example.com",
        full_name="Secret User",
        password_hash="hash",
    )
    db_session.add_all([workspace, user])
    db_session.flush()

    reference = secret_manager.create_secret_reference(
        db_session,
        tenant_id=tenant.id,
        workspace_id=workspace.id,
        created_by_user_id=user.id,
        name="openai_api_key",
        secret_kind="provider_credential",
        secret_value="sk-live-abc123",
        backend="db_encrypted",
    )
    db_session.commit()

    stored = db_session.scalar(select(SecretValue).where(SecretValue.secret_reference_id == reference.id))
    assert stored is not None
    assert "sk-live-abc123" not in stored.encrypted_value

    resolved = secret_manager.resolve_secret(db_session, reference.id)
    assert resolved == "sk-live-abc123"


def test_env_secret_fallback_retrieval(db_session: Session, monkeypatch) -> None:
    tenant = Tenant(name="Env Secret Tenant")
    db_session.add(tenant)
    db_session.flush()

    monkeypatch.setenv("AIDPG_TEST_ENV_SECRET", "env-secret-value")

    reference = secret_manager.create_secret_reference(
        db_session,
        tenant_id=tenant.id,
        workspace_id=None,
        created_by_user_id=None,
        name="slack_webhook",
        secret_kind="provider_credential",
        secret_value=None,
        backend="env",
        external_key="AIDPG_TEST_ENV_SECRET",
    )
    db_session.commit()

    resolved = secret_manager.resolve_secret(db_session, reference.id)
    assert resolved == "env-secret-value"


def test_redaction_utility_masks_sensitive_payloads() -> None:
    payload = {
        "password": "super-secret",
        "nested": {
            "api_key": "xyz",
            "authorization": "Bearer abcd.efgh.ijkl",
            "safe": "ok",
        },
    }

    redacted = redact_mapping(payload)

    assert redacted["password"] == REDACTED
    assert redacted["nested"]["api_key"] == REDACTED
    assert redacted["nested"]["authorization"] == REDACTED
    assert redacted["nested"]["safe"] == "ok"
