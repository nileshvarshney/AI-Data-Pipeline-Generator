from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.security import hash_password
from app.db.models import (
    LLMModel,
    LLMProviderConfig,
    PipelineArtifact,
    PipelineArtifactBundle,
    PipelineArtifactFile,
    PipelinePlan,
    PipelineProject,
    PipelineRequirementIntake,
    PipelineVersion,
    Role,
    SecretReference,
    SourceColumn,
    SourceConnection,
    SourceProfile,
    SourceSchema,
    SourceSystem,
    SourceTable,
    TableRelationship,
    Tenant,
    User,
    UserWorkspaceRole,
    Workspace,
    WorkspaceAllowedModel,
    WorkspaceSetting,
)
from app.services.rbac import ensure_default_rbac_seed

MODEL_GOVERNANCE_KEY = "model_governance"
DEPLOYMENT_MODE_KEY = "deployment_mode"


def _ensure_tenant(db: Session, settings: Settings) -> Tenant:
    tenant = db.scalar(select(Tenant).where(Tenant.name == settings.demo_tenant_name))
    if tenant is None:
        tenant = Tenant(name=settings.demo_tenant_name)
        db.add(tenant)
        db.flush()
    return tenant


def _ensure_workspace(db: Session, settings: Settings, tenant: Tenant) -> Workspace:
    workspace = db.scalar(
        select(Workspace).where(
            Workspace.tenant_id == tenant.id,
            Workspace.slug == settings.demo_workspace_slug,
        )
    )
    if workspace is None:
        workspace = Workspace(
            tenant_id=tenant.id,
            name=settings.demo_workspace_name,
            slug=settings.demo_workspace_slug,
            is_active=True,
        )
        db.add(workspace)
        db.flush()
    return workspace


def _ensure_user(db: Session, settings: Settings, tenant: Tenant) -> User:
    user = db.scalar(select(User).where(User.email == settings.demo_admin_email.lower()))
    if user is None:
        user = User(
            tenant_id=tenant.id,
            email=settings.demo_admin_email.lower(),
            full_name=settings.demo_admin_name,
            password_hash=hash_password(settings.demo_admin_password),
            is_active=True,
        )
        db.add(user)
        db.flush()
    else:
        user.full_name = settings.demo_admin_name
        user.password_hash = hash_password(settings.demo_admin_password)
        user.is_active = True
    return user


def _ensure_admin_role(db: Session) -> Role:
    role = db.scalar(select(Role).where(Role.key == "admin"))
    if role is None:
        msg = "admin role not found after RBAC seed"
        raise RuntimeError(msg)
    return role


def _ensure_workspace_role(db: Session, user: User, workspace: Workspace, admin_role: Role) -> None:
    assignment = db.scalar(
        select(UserWorkspaceRole).where(
            UserWorkspaceRole.user_id == user.id,
            UserWorkspaceRole.workspace_id == workspace.id,
        )
    )
    if assignment is None:
        db.add(
            UserWorkspaceRole(
                user_id=user.id,
                workspace_id=workspace.id,
                role_id=admin_role.id,
            )
        )
    else:
        assignment.role_id = admin_role.id


def _upsert_workspace_setting(
    db: Session,
    workspace: Workspace,
    user: User,
    key: str,
    value_json: dict[str, Any],
) -> None:
    setting = db.scalar(
        select(WorkspaceSetting).where(
            WorkspaceSetting.workspace_id == workspace.id,
            WorkspaceSetting.key == key,
        )
    )
    if setting is None:
        db.add(
            WorkspaceSetting(
                workspace_id=workspace.id,
                updated_by_user_id=user.id,
                key=key,
                value_json=value_json,
            )
        )
    else:
        setting.updated_by_user_id = user.id
        setting.value_json = value_json


def _ensure_provider_config(
    db: Session,
    *,
    tenant: Tenant,
    workspace: Workspace,
    provider_name: str,
    enabled: bool,
    base_url: str | None,
    timeout_seconds: int,
    retry_count: int,
    metadata_json: dict[str, Any],
) -> LLMProviderConfig:
    config = db.scalar(
        select(LLMProviderConfig).where(
            LLMProviderConfig.tenant_id == tenant.id,
            LLMProviderConfig.workspace_id == workspace.id,
            LLMProviderConfig.provider_name == provider_name,
        )
    )
    if config is None:
        config = LLMProviderConfig(
            tenant_id=tenant.id,
            workspace_id=workspace.id,
            provider_name=provider_name,
            enabled=enabled,
            base_url=base_url,
            timeout_seconds=timeout_seconds,
            retry_count=retry_count,
            metadata_json=metadata_json,
        )
        db.add(config)
        db.flush()
    else:
        config.enabled = enabled
        config.base_url = base_url
        config.timeout_seconds = timeout_seconds
        config.retry_count = retry_count
        config.metadata_json = metadata_json
    return config


def _ensure_model(
    db: Session,
    *,
    provider_config: LLMProviderConfig,
    model_name: str,
    capability_tags: list[str],
    context_window: int | None,
    max_output_tokens: int | None,
    local_private_flag: bool,
    enterprise_approved_flag: bool,
) -> LLMModel:
    model = db.scalar(
        select(LLMModel).where(
            LLMModel.provider_config_id == provider_config.id,
            LLMModel.model_name == model_name,
        )
    )
    if model is None:
        model = LLMModel(
            provider_config_id=provider_config.id,
            model_name=model_name,
            capability_tags=capability_tags,
            context_window=context_window,
            max_output_tokens=max_output_tokens,
            local_private_flag=local_private_flag,
            enterprise_approved_flag=enterprise_approved_flag,
            enabled=True,
            metadata_json={"demo": True},
        )
        db.add(model)
        db.flush()
    else:
        model.capability_tags = capability_tags
        model.context_window = context_window
        model.max_output_tokens = max_output_tokens
        model.local_private_flag = local_private_flag
        model.enterprise_approved_flag = enterprise_approved_flag
        model.enabled = True
    return model


def _ensure_workspace_allowed_model(db: Session, workspace: Workspace, model: LLMModel) -> None:
    exists = db.scalar(
        select(WorkspaceAllowedModel).where(
            WorkspaceAllowedModel.workspace_id == workspace.id,
            WorkspaceAllowedModel.llm_model_id == model.id,
        )
    )
    if exists is None:
        db.add(WorkspaceAllowedModel(workspace_id=workspace.id, llm_model_id=model.id))


def _ensure_source_metadata(db: Session, tenant: Tenant, workspace: Workspace, user: User) -> None:
    source_system = db.scalar(select(SourceSystem).where(SourceSystem.key == "csv"))
    if source_system is None:
        source_system = SourceSystem(
            key="csv",
            display_name="CSV",
            description="Local uploaded CSV files",
            is_enabled=True,
            capabilities_json={"upload": True, "profiling": True},
        )
        db.add(source_system)
        db.flush()

    connection = db.scalar(
        select(SourceConnection).where(
            SourceConnection.workspace_id == workspace.id,
            SourceConnection.name == "demo_sales_csv",
        )
    )
    if connection is None:
        connection = SourceConnection(
            tenant_id=tenant.id,
            workspace_id=workspace.id,
            source_system_id=source_system.id,
            created_by_user_id=user.id,
            name="demo_sales_csv",
            description="Seeded demo sales source",
            status="ready",
            connection_config_json={
                "file_name": "demo_sales.csv",
                "table_name": "sales_orders",
                "file_size_bytes": 4821,
                "sha256": "demo-seeded-source",
            },
        )
        db.add(connection)
        db.flush()

    schema = db.scalar(
        select(SourceSchema).where(
            SourceSchema.source_connection_id == connection.id,
            SourceSchema.name == "public",
        )
    )
    if schema is None:
        schema = SourceSchema(source_connection_id=connection.id, name="public", normalized_name="public", metadata_json={})
        db.add(schema)
        db.flush()

    orders_table = db.scalar(
        select(SourceTable).where(
            SourceTable.source_schema_id == schema.id,
            SourceTable.name == "sales_orders",
        )
    )
    if orders_table is None:
        orders_table = SourceTable(
            source_connection_id=connection.id,
            source_schema_id=schema.id,
            name="sales_orders",
            normalized_name="sales_orders",
            row_count=1240,
            metadata_json={"demo": True},
        )
        db.add(orders_table)
        db.flush()

    customers_table = db.scalar(
        select(SourceTable).where(
            SourceTable.source_schema_id == schema.id,
            SourceTable.name == "customers",
        )
    )
    if customers_table is None:
        customers_table = SourceTable(
            source_connection_id=connection.id,
            source_schema_id=schema.id,
            name="customers",
            normalized_name="customers",
            row_count=320,
            metadata_json={"demo": True},
        )
        db.add(customers_table)
        db.flush()

    order_columns = [
        ("order_id", "integer", False, 1),
        ("customer_id", "integer", False, 2),
        ("order_total", "numeric", True, 3),
        ("order_date", "date", True, 4),
    ]
    for name, data_type, nullable, ordinal in order_columns:
        existing = db.scalar(
            select(SourceColumn).where(
                SourceColumn.source_table_id == orders_table.id,
                SourceColumn.name == name,
            )
        )
        if existing is None:
            db.add(
                SourceColumn(
                    source_connection_id=connection.id,
                    source_table_id=orders_table.id,
                    name=name,
                    normalized_name=name,
                    data_type=data_type,
                    is_nullable=nullable,
                    ordinal_position=ordinal,
                    metadata_json={},
                )
            )

    customer_columns = [
        ("customer_id", "integer", False, 1),
        ("customer_name", "text", True, 2),
        ("region", "text", True, 3),
    ]
    for name, data_type, nullable, ordinal in customer_columns:
        existing = db.scalar(
            select(SourceColumn).where(
                SourceColumn.source_table_id == customers_table.id,
                SourceColumn.name == name,
            )
        )
        if existing is None:
            db.add(
                SourceColumn(
                    source_connection_id=connection.id,
                    source_table_id=customers_table.id,
                    name=name,
                    normalized_name=name,
                    data_type=data_type,
                    is_nullable=nullable,
                    ordinal_position=ordinal,
                    metadata_json={},
                )
            )

    profile = db.scalar(select(SourceProfile).where(SourceProfile.source_table_id == orders_table.id))
    if profile is None:
        db.add(
            SourceProfile(
                source_connection_id=connection.id,
                source_table_id=orders_table.id,
                profile_json={
                    "row_count": 1240,
                    "null_percentages": {"order_total": 0.01},
                    "distinct_counts": {"order_id": 1240, "customer_id": 319},
                    "sample_rows": [
                        {"order_id": 1, "customer_id": 17, "order_total": 420.5, "order_date": "2025-01-03"},
                        {"order_id": 2, "customer_id": 38, "order_total": 89.2, "order_date": "2025-01-04"},
                    ],
                },
            )
        )

    relationship = db.scalar(
        select(TableRelationship).where(
            TableRelationship.source_connection_id == connection.id,
            TableRelationship.from_source_table_id == orders_table.id,
            TableRelationship.to_source_table_id == customers_table.id,
            TableRelationship.from_column_name == "customer_id",
            TableRelationship.to_column_name == "customer_id",
        )
    )
    if relationship is None:
        db.add(
            TableRelationship(
                source_connection_id=connection.id,
                from_source_table_id=orders_table.id,
                to_source_table_id=customers_table.id,
                from_column_name="customer_id",
                to_column_name="customer_id",
                relationship_type="many_to_one",
                confidence_score=0.96,
                inference_method="name+type+overlap",
                rationale="High overlap in customer_id values with compatible integer datatype.",
                review_status="accepted",
                reviewed_by_user_id=user.id,
                reviewed_at=datetime.now(UTC).isoformat(),
                metadata_json={"demo": True},
                notes="Accepted in demo seed.",
            )
        )


def _ensure_prompt_inputs(db: Session, tenant: Tenant, workspace: Workspace, user: User, llm_model: LLMModel) -> None:
    provider_config = db.get(LLMProviderConfig, llm_model.provider_config_id)
    if provider_config is None:
        return

    samples = [
        ("Retail Revenue Recovery", "Improve conversion and retention reporting with trustworthy weekly marts."),
        ("Inventory Risk Monitor", "Create warehouse-friendly marts to flag low-stock and delayed replenishment."),
        ("Marketing Attribution", "Build campaign attribution marts with clear assumptions and DQ rules."),
    ]
    for project_name, goal in samples:
        existing = db.scalar(
            select(PipelineRequirementIntake).where(
                PipelineRequirementIntake.workspace_id == workspace.id,
                PipelineRequirementIntake.project_name == project_name,
            )
        )
        if existing is None:
            db.add(
                PipelineRequirementIntake(
                    tenant_id=tenant.id,
                    workspace_id=workspace.id,
                    actor_user_id=user.id,
                    project_name=project_name,
                    business_goal=goal,
                    selected_source_connection_ids=[],
                    selected_tables=["public.sales_orders", "public.customers"],
                    target_platform="postgresql_dbt",
                    design_pattern="staging+mart",
                    selected_provider_config_id=provider_config.id,
                    selected_llm_model_id=llm_model.id,
                    compare_llm_model_ids=[],
                    status="submitted",
                    metadata_json={"demo": True},
                )
            )


def _ensure_project_and_artifacts(
    db: Session,
    tenant: Tenant,
    workspace: Workspace,
    user: User,
    llm_model: LLMModel,
) -> None:
    provider_config = db.get(LLMProviderConfig, llm_model.provider_config_id)
    if provider_config is None:
        return

    plan = db.scalar(
        select(PipelinePlan).where(
            PipelinePlan.workspace_id == workspace.id,
            PipelinePlan.requirement_text == "Create a robust sales + customer mart with quality controls.",
        )
    )
    if plan is None:
        plan = PipelinePlan(
            tenant_id=tenant.id,
            workspace_id=workspace.id,
            actor_user_id=user.id,
            requirement_text="Create a robust sales + customer mart with quality controls.",
            plan_json={
                "summary": "Build a medallion-style flow from raw sales data into marts for revenue and customer KPIs.",
                "assumptions": ["Daily data arrival", "Order IDs are unique"],
                "source_tables": ["public.sales_orders", "public.customers"],
                "layer_design": [
                    {"layer": "raw", "description": "Landing external source extracts"},
                    {"layer": "staging", "description": "Conformed column naming and typing"},
                    {"layer": "marts", "description": "Business-facing star schema marts"},
                ],
                "data_quality_rules": [
                    "sales_orders.order_id must be unique",
                    "sales_orders.customer_id must exist in customers.customer_id",
                ],
            },
            status="approved",
            provider_config_id=provider_config.id,
            llm_model_id=llm_model.id,
            metadata_json={"demo": True},
        )
        db.add(plan)
        db.flush()

    project = db.scalar(
        select(PipelineProject).where(
            PipelineProject.workspace_id == workspace.id,
            PipelineProject.slug == "demo-sales-foundation",
        )
    )
    if project is None:
        project = PipelineProject(
            tenant_id=tenant.id,
            workspace_id=workspace.id,
            created_by_user_id=user.id,
            name="Demo Sales Foundation",
            slug="demo-sales-foundation",
            description="Investor demo project seeded for guided walkthroughs.",
            status="active",
            metadata_json={
                "deployment_mode": "hybrid",
                "control_plane": "platform-managed",
                "execution_plane": "customer-managed",
                "demo": True,
            },
        )
        db.add(project)
        db.flush()

    bundle = db.scalar(
        select(PipelineArtifactBundle).where(
            PipelineArtifactBundle.workspace_id == workspace.id,
            PipelineArtifactBundle.pipeline_plan_id == plan.id,
            PipelineArtifactBundle.target_format == "postgresql_dbt",
        )
    )
    if bundle is None:
        bundle = PipelineArtifactBundle(
            tenant_id=tenant.id,
            workspace_id=workspace.id,
            actor_user_id=user.id,
            pipeline_plan_id=plan.id,
            target_format="postgresql_dbt",
            storage_backend="local_fs",
            storage_prefix="demo-seed/demo-sales-foundation/v1",
            status="generated",
            metadata_json={"demo": True},
        )
        db.add(bundle)
        db.flush()

    files = [
        ("README.md", "readme", "# Demo Sales Foundation\n\nSeeded demo artifact set for walkthrough."),
        ("dbt_project.yml", "config", "name: demo_sales_foundation\nversion: 1.0.0"),
        ("models/staging/stg_sales_orders.sql", "sql", "select * from {{ source('raw', 'sales_orders') }}"),
        ("models/marts/fct_sales.sql", "sql", "select order_id, customer_id, order_total from {{ ref('stg_sales_orders') }}"),
    ]
    for relative_path, artifact_type, content_text in files:
        existing_file = db.scalar(
            select(PipelineArtifactFile).where(
                PipelineArtifactFile.bundle_id == bundle.id,
                PipelineArtifactFile.relative_path == relative_path,
            )
        )
        if existing_file is None:
            db.add(
                PipelineArtifactFile(
                    bundle_id=bundle.id,
                    relative_path=relative_path,
                    artifact_type=artifact_type,
                    content_text=content_text,
                    byte_size=len(content_text.encode("utf-8")),
                    storage_uri=f"demo://{relative_path}",
                    metadata_json={"demo": True},
                )
            )

    version = db.scalar(
        select(PipelineVersion).where(
            PipelineVersion.project_id == project.id,
            PipelineVersion.version_number == 1,
        )
    )
    now = datetime.now(UTC).isoformat()
    if version is None:
        version = PipelineVersion(
            project_id=project.id,
            generated_by_user_id=user.id,
            approved_by_user_id=user.id,
            pipeline_plan_id=plan.id,
            pipeline_artifact_bundle_id=bundle.id,
            generated_provider_config_id=provider_config.id,
            generated_llm_model_id=llm_model.id,
            version_number=1,
            state="approved",
            summary="Seeded approved version for platform demo walkthrough.",
            change_notes="Initial demo version",
            approval_notes="Approved for demo readiness",
            approved_at=now,
            metadata_json={"demo": True},
        )
        db.add(version)
        db.flush()
    else:
        version.state = "approved"
        version.pipeline_artifact_bundle_id = bundle.id
        version.pipeline_plan_id = plan.id
        version.generated_provider_config_id = provider_config.id
        version.generated_llm_model_id = llm_model.id
        version.approved_by_user_id = user.id
        version.approved_at = now
        version.metadata_json = {"demo": True}

    for relative_path, artifact_type, content_text in files:
        existing = db.scalar(
            select(PipelineArtifact).where(
                PipelineArtifact.pipeline_version_id == version.id,
                PipelineArtifact.relative_path == relative_path,
            )
        )
        if existing is None:
            db.add(
                PipelineArtifact(
                    pipeline_version_id=version.id,
                    relative_path=relative_path,
                    artifact_type=artifact_type,
                    content_text=content_text,
                    byte_size=len(content_text.encode("utf-8")),
                    storage_uri=f"demo://{relative_path}",
                    metadata_json={"demo": True},
                )
            )
    db.flush()


def _ensure_safe_demo_secret_refs(db: Session, tenant: Tenant, workspace: Workspace, user: User) -> None:
    refs = [
        ("demo_openai_api_key", "OPENAI_API_KEY", "provider_credential"),
    ]
    for name, external_key, secret_kind in refs:
        existing = db.scalar(
            select(SecretReference).where(
                SecretReference.tenant_id == tenant.id,
                SecretReference.name == name,
            )
        )
        if existing is None:
            db.add(
                SecretReference(
                    tenant_id=tenant.id,
                    workspace_id=workspace.id,
                    created_by_user_id=user.id,
                    name=name,
                    secret_kind=secret_kind,
                    backend="env",
                    external_key=external_key,
                    metadata_json={"demo": True, "note": "No plaintext credential stored"},
                )
            )


def seed_demo_data(db: Session, settings: Settings) -> None:
    if not settings.demo_mode or not settings.demo_seed_on_startup:
        return

    ensure_default_rbac_seed(db)
    tenant = _ensure_tenant(db, settings)
    workspace = _ensure_workspace(db, settings, tenant)
    user = _ensure_user(db, settings, tenant)
    admin_role = _ensure_admin_role(db)
    _ensure_workspace_role(db, user, workspace, admin_role)
    _ensure_safe_demo_secret_refs(db, tenant, workspace, user)

    openai = _ensure_provider_config(
        db,
        tenant=tenant,
        workspace=workspace,
        provider_name="openai",
        enabled=False,
        base_url="https://api.openai.com/v1",
        timeout_seconds=30,
        retry_count=2,
        metadata_json={"demo": True, "safe_mode": True, "note": "Disabled by default in demo seed"},
    )
    ollama = _ensure_provider_config(
        db,
        tenant=tenant,
        workspace=workspace,
        provider_name="ollama",
        enabled=True,
        base_url="http://localhost:11434",
        timeout_seconds=30,
        retry_count=2,
        metadata_json={"demo": True, "safe_mode": True},
    )

    gpt_fast = _ensure_model(
        db,
        provider_config=openai,
        model_name="gpt-4o-mini",
        capability_tags=["fast", "general", "reasoning"],
        context_window=128000,
        max_output_tokens=8192,
        local_private_flag=False,
        enterprise_approved_flag=True,
    )
    _ensure_workspace_allowed_model(db, workspace, gpt_fast)

    gpt_reasoning = _ensure_model(
        db,
        provider_config=openai,
        model_name="gpt-4.1",
        capability_tags=["reasoning", "quality", "planning"],
        context_window=128000,
        max_output_tokens=8192,
        local_private_flag=False,
        enterprise_approved_flag=True,
    )
    _ensure_workspace_allowed_model(db, workspace, gpt_reasoning)

    llama_local = _ensure_model(
        db,
        provider_config=ollama,
        model_name="llama3.1:8b",
        capability_tags=["local", "private", "fast"],
        context_window=32768,
        max_output_tokens=4096,
        local_private_flag=True,
        enterprise_approved_flag=False,
    )
    _ensure_workspace_allowed_model(db, workspace, llama_local)

    _upsert_workspace_setting(
        db,
        workspace,
        user,
        DEPLOYMENT_MODE_KEY,
        {"mode": "hybrid"},
    )
    _upsert_workspace_setting(
        db,
        workspace,
        user,
        MODEL_GOVERNANCE_KEY,
        {
            "default_provider_config_id": str(openai.id),
            "default_llm_model_id": str(gpt_fast.id),
            "allowed_model_ids": [str(gpt_fast.id), str(gpt_reasoning.id), str(llama_local.id)],
            "fallback_model_ids": [str(gpt_reasoning.id), str(llama_local.id)],
            "enterprise_approved_only": False,
            "local_only_mode": False,
            "routing_mode": "manual",
            "demo": True,
        },
    )

    _ensure_source_metadata(db, tenant, workspace, user)
    _ensure_prompt_inputs(db, tenant, workspace, user, gpt_fast)
    _ensure_project_and_artifacts(db, tenant, workspace, user, gpt_fast)
