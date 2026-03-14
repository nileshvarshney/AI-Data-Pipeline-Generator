from sqlalchemy.orm import Session

from app.db.models import Tenant, Workspace
from app.llm.health import ProviderHealthService
from app.llm.registry import ProviderRegistry
from app.services.provider_config import ProviderConfigCreate, provider_config_service


def test_provider_health_unregistered_status(db_session: Session) -> None:
    tenant = Tenant(name="Health Tenant")
    db_session.add(tenant)
    db_session.flush()

    workspace = Workspace(tenant_id=tenant.id, name="Health Workspace", slug="health-workspace")
    db_session.add(workspace)
    db_session.flush()

    provider_config_service.create_config(
        db_session,
        ProviderConfigCreate(
            tenant_id=str(tenant.id),
            workspace_id=str(workspace.id),
            provider_name="unimplemented-provider",
            enabled=True,
        ),
    )
    db_session.commit()

    service = ProviderHealthService(ProviderRegistry())
    statuses = service.check_enabled_provider_configs(db_session)

    assert len(statuses) == 1
    assert statuses[0].status == "unregistered"
