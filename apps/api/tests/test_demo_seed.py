from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models import (
    LLMModel,
    LLMProviderConfig,
    PipelineArtifact,
    PipelineProject,
    PipelineRequirementIntake,
    SourceConnection,
    SourceTable,
    User,
    Workspace,
)
from app.services.demo_seed import seed_demo_data


def test_demo_seed_creates_presentation_data(db_session: Session) -> None:
    settings = Settings(
        demo_mode=True,
        demo_seed_on_startup=True,
        demo_admin_email="demo-admin@aidpg.local",
    )

    seed_demo_data(db_session, settings)
    db_session.commit()

    user = db_session.scalar(select(User).where(User.email == "demo-admin@aidpg.local"))
    assert user is not None

    workspace = db_session.scalar(select(Workspace).where(Workspace.slug == settings.demo_workspace_slug))
    assert workspace is not None

    provider_configs = db_session.scalars(
        select(LLMProviderConfig).where(LLMProviderConfig.workspace_id == workspace.id)
    ).all()
    assert len(provider_configs) >= 2

    models = db_session.scalars(
        select(LLMModel).join(LLMProviderConfig, LLMModel.provider_config_id == LLMProviderConfig.id).where(
            LLMProviderConfig.workspace_id == workspace.id
        )
    ).all()
    assert len(models) >= 3

    connection = db_session.scalar(
        select(SourceConnection).where(
            SourceConnection.workspace_id == workspace.id,
            SourceConnection.name == "demo_sales_csv",
        )
    )
    assert connection is not None

    tables = db_session.scalars(select(SourceTable).where(SourceTable.source_connection_id == connection.id)).all()
    assert {table.name for table in tables} >= {"sales_orders", "customers"}

    projects = db_session.scalars(select(PipelineProject).where(PipelineProject.workspace_id == workspace.id)).all()
    assert any(project.slug == "demo-sales-foundation" for project in projects)

    artifacts = db_session.scalars(select(PipelineArtifact)).all()
    assert artifacts

    intakes = db_session.scalars(select(PipelineRequirementIntake).where(PipelineRequirementIntake.workspace_id == workspace.id)).all()
    assert len(intakes) >= 3


def test_demo_seed_is_idempotent(db_session: Session) -> None:
    settings = Settings(demo_mode=True, demo_seed_on_startup=True)
    seed_demo_data(db_session, settings)
    seed_demo_data(db_session, settings)
    db_session.commit()

    demo_user_count = len(db_session.scalars(select(User).where(User.email == settings.demo_admin_email.lower())).all())
    demo_workspace_count = len(
        db_session.scalars(select(Workspace).where(Workspace.slug == settings.demo_workspace_slug)).all()
    )
    demo_source_count = len(
        db_session.scalars(select(SourceConnection).where(SourceConnection.name == "demo_sales_csv")).all()
    )
    assert demo_user_count == 1
    assert demo_workspace_count == 1
    assert demo_source_count == 1
