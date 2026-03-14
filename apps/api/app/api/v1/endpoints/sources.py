from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_current_workspace, require_permissions
from app.core.config import get_settings
from app.core.redaction import redact_value
from app.db.models import SourceColumn, SourceConnection, SourceProfile, SourceSchema, SourceSystem, SourceTable, User, Workspace
from app.db.session import get_db
from app.schemas.source import (
    BigQueryConnectionCreateIn,
    CSVUploadOut,
    GoogleSheetsConnectionCreateIn,
    GoogleSheetsMetadataOut,
    GoogleSheetsSelectTabIn,
    PostgresConnectionCreateIn,
    SpannerConnectionCreateIn,
    SnowflakeConnectionCreateIn,
    SourceColumnListOut,
    SourceConnectionOut,
    SourceDetailOut,
    RelationshipInferenceOut,
    RelationshipReviewUpdateIn,
    SourceIntrospectIn,
    SourceIntrospectOut,
    SourceOverviewItemOut,
    SourceProfileOut,
    SourceSampleRowsOut,
    SourceSchemaDetailOut,
    SourceSchemaListOut,
    SourceSchemaOut,
    SourceTableDetailOut,
    SourceTableListOut,
    TableRelationshipsOut,
    SourceTestConnectionOut,
)
from app.db.models.source import TableRelationship
from app.secrets import secret_manager
from app.services.audit import write_audit_log
from app.services.schema_intelligence import schema_intelligence_service
from app.services.source_connections import SourceConnectionCreate, source_connection_service

router = APIRouter(prefix="/sources", tags=["sources"])
workspace_read_required = Depends(require_permissions({"workspace.read"}))
workspace_manage_required = Depends(require_permissions({"workspace.manage"}))


def _build_default_connection_name(file_name: str) -> str:
    stem = Path(file_name).stem
    safe_stem = "".join(ch if ch.isalnum() or ch in {"-", "_"} else "-" for ch in stem).strip("-")
    if not safe_stem:
        safe_stem = "csv-upload"
    return f"{safe_stem}-{uuid4().hex[:8]}"


def _resolve_source_connection(
    db: Session,
    *,
    connection_id: str,
    user: User,
    workspace: Workspace,
) -> SourceConnection:
    connection = source_connection_service.get_connection(
        db,
        connection_id=connection_id,
        tenant_id=str(user.tenant_id),
        workspace_id=str(workspace.id),
    )
    if connection is None:
        raise HTTPException(status_code=404, detail="source_connection_not_found")
    return connection


def _audit_source_change(
    *,
    db: Session,
    user: User,
    workspace: Workspace,
    request: Request,
    action_type: str,
    target_id: str,
    metadata: dict[str, object] | None = None,
) -> None:
    write_audit_log(
        db,
        tenant_id=user.tenant_id,
        workspace_id=workspace.id,
        actor_user_id=user.id,
        action_type=action_type,
        target_type="source_connection",
        target_id=target_id,
        metadata=metadata or {},
        request_id=getattr(request.state, "request_id", None),
    )


def _resolve_schema_table(
    db: Session,
    *,
    connection_id: UUID,
    schema_name: str | None,
    table_name: str | None,
) -> tuple[SourceSchema, SourceTable]:
    schema_query = select(SourceSchema).where(SourceSchema.source_connection_id == connection_id)
    table_query = select(SourceTable).where(SourceTable.source_connection_id == connection_id)
    if schema_name:
        schema_query = schema_query.where(SourceSchema.name == schema_name)
    if table_name:
        table_query = table_query.where(SourceTable.name == table_name)

    schema = db.scalar(schema_query.order_by(SourceSchema.name.asc()))
    table = db.scalar(table_query.order_by(SourceTable.name.asc()))
    if schema is None or table is None:
        raise HTTPException(status_code=404, detail="source_schema_or_table_not_found")
    return schema, table


@router.get("", response_model=list[SourceConnectionOut], dependencies=[workspace_read_required])
def list_sources(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> list[SourceConnectionOut]:
    rows = source_connection_service.list_connections(
        db,
        tenant_id=str(user.tenant_id),
        workspace_id=str(workspace.id),
    )
    systems = {
        row.id: row
        for row in db.scalars(select(SourceSystem).where(SourceSystem.id.in_([item.source_system_id for item in rows]))).all()
    }
    output = []
    for row in rows:
        file_name = None
        if isinstance(row.connection_config_json, dict):
            file_name = row.connection_config_json.get("file_name")
        system = systems.get(row.source_system_id)
        output.append(
            SourceConnectionOut(
                id=str(row.id),
                name=row.name,
                source_system_key=system.key if system else "unknown",
                status=row.status,
                file_name=file_name,
            )
        )
    return output


@router.get("/overview", response_model=list[SourceOverviewItemOut], dependencies=[workspace_read_required])
def list_sources_overview(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> list[SourceOverviewItemOut]:
    connections = source_connection_service.list_connections(
        db,
        tenant_id=str(user.tenant_id),
        workspace_id=str(workspace.id),
    )
    systems = {
        row.id: row
        for row in db.scalars(select(SourceSystem).where(SourceSystem.id.in_([item.source_system_id for item in connections]))).all()
    }
    out: list[SourceOverviewItemOut] = []
    for connection in connections:
        schema_count = len(
            db.scalars(select(SourceSchema).where(SourceSchema.source_connection_id == connection.id)).all()
        )
        table_count = len(
            db.scalars(select(SourceTable).where(SourceTable.source_connection_id == connection.id)).all()
        )
        system = systems.get(connection.source_system_id)
        out.append(
            SourceOverviewItemOut(
                id=str(connection.id),
                name=connection.name,
                source_system_key=system.key if system else "unknown",
                status=connection.status,
                schema_count=schema_count,
                table_count=table_count,
            )
        )
    return out


@router.post("/csv/upload", response_model=CSVUploadOut, dependencies=[workspace_manage_required])
def upload_csv(
    request: Request,
    file: UploadFile = File(...),
    connection_name: str | None = Form(default=None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> CSVUploadOut:
    settings = get_settings()
    if not file.filename:
        raise HTTPException(status_code=400, detail="csv_filename_required")
    if not file.filename.lower().endswith(".csv"):
        raise HTTPException(status_code=400, detail="only_csv_files_supported")

    upload_dir = Path(settings.csv_upload_dir).resolve()
    upload_dir.mkdir(parents=True, exist_ok=True)

    file_id = uuid4().hex
    destination = upload_dir / f"{file_id}.csv"
    hasher = hashlib.sha256()
    size = 0
    max_bytes = int(settings.csv_max_upload_bytes)

    with destination.open("wb") as output:
        while True:
            chunk = file.file.read(1024 * 1024)
            if not chunk:
                break
            size += len(chunk)
            if size > max_bytes:
                output.close()
                destination.unlink(missing_ok=True)
                raise HTTPException(status_code=413, detail="csv_file_too_large")
            hasher.update(chunk)
            output.write(chunk)

    table_name = Path(file.filename).stem.lower().replace("-", "_").replace(" ", "_")
    source_connection_service.upsert_source_system(
        db,
        key="csv",
        display_name="CSV",
        description="Local uploaded CSV files",
        capabilities={"upload": True, "profiling": True},
    )
    connection = source_connection_service.create_connection(
        db,
        SourceConnectionCreate(
            tenant_id=str(user.tenant_id),
            workspace_id=str(workspace.id),
            source_system_key="csv",
            name=connection_name or _build_default_connection_name(file.filename),
            created_by_user_id=str(user.id),
            connection_config={
                "file_path": str(destination),
                "file_name": file.filename,
                "table_name": table_name,
                "file_size_bytes": size,
                "sha256": hasher.hexdigest(),
                "content_type": file.content_type,
                "max_distinct_scan_rows": settings.csv_profile_max_distinct_scan_rows,
            },
        ),
    )
    source_connection_service.test_connection(
        db,
        connection_id=str(connection.id),
        tenant_id=str(user.tenant_id),
        workspace_id=str(workspace.id),
    )
    normalized = source_connection_service.refresh_metadata(
        db,
        connection_id=str(connection.id),
        tenant_id=str(user.tenant_id),
        workspace_id=str(workspace.id),
    )
    schema_intelligence_service.infer_for_connection(db, connection=connection)
    _audit_source_change(
        db=db,
        user=user,
        workspace=workspace,
        request=request,
        action_type="source.csv.upload",
        target_id=str(connection.id),
        metadata={"file_name": file.filename, "row_count": normalized.tables[0].row_count if normalized.tables else 0},
    )
    db.commit()

    if not normalized.tables:
        raise HTTPException(status_code=500, detail="csv_metadata_persist_failed")
    table = normalized.tables[0]
    columns = [c for c in normalized.columns if c.schema_name == table.schema_name and c.table_name == table.table_name]
    return CSVUploadOut(
        source_connection_id=str(connection.id),
        source_system="csv",
        file_name=file.filename,
        table_name=table.table_name,
        row_count=table.row_count or 0,
        columns=[
            {
                "name": column.column_name,
                "data_type": column.data_type,
                "is_nullable": column.is_nullable,
                "ordinal_position": column.ordinal_position,
            }
            for column in columns
        ],
    )


@router.post("/postgres/connections", response_model=SourceConnectionOut, dependencies=[workspace_manage_required])
def create_postgres_connection(
    payload: PostgresConnectionCreateIn,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> SourceConnectionOut:
    if payload.secret_backend == "db_encrypted" and not payload.password:
        raise HTTPException(status_code=400, detail="password_required_for_db_encrypted")
    if payload.secret_backend == "env" and not payload.env_key:
        raise HTTPException(status_code=400, detail="env_key_required_for_env_backend")

    source_connection_service.upsert_source_system(
        db,
        key="postgres",
        display_name="PostgreSQL",
        description="PostgreSQL source connector",
        capabilities={"introspection": True, "profiling": True},
    )

    try:
        secret_ref = secret_manager.create_secret_reference(
            db,
            tenant_id=user.tenant_id,
            workspace_id=workspace.id,
            created_by_user_id=user.id,
            name=payload.secret_name,
            secret_kind="source_credential",
            secret_value=payload.password,
            backend=payload.secret_backend,
            external_key=payload.env_key,
            metadata={"source_system": "postgres"},
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    connection = source_connection_service.create_connection(
        db,
        SourceConnectionCreate(
            tenant_id=str(user.tenant_id),
            workspace_id=str(workspace.id),
            source_system_key="postgres",
            name=payload.name,
            created_by_user_id=str(user.id),
            connection_config={
                "host": payload.host,
                "port": payload.port,
                "database": payload.database,
                "username": payload.username,
                "ssl_mode": payload.ssl_mode,
                "connect_timeout_seconds": payload.connect_timeout_seconds,
            },
            secret_reference_id=str(secret_ref.id),
        ),
    )
    _audit_source_change(
        db=db,
        user=user,
        workspace=workspace,
        request=request,
        action_type="source.connection.create",
        target_id=str(connection.id),
        metadata={"source_system": "postgres", "name": connection.name},
    )
    db.commit()
    return SourceConnectionOut(
        id=str(connection.id),
        name=connection.name,
        source_system_key="postgres",
        status=connection.status,
        file_name=None,
    )


@router.post("/google-sheets/connections", response_model=SourceConnectionOut, dependencies=[workspace_manage_required])
def create_google_sheets_connection(
    payload: GoogleSheetsConnectionCreateIn,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> SourceConnectionOut:
    if payload.secret_backend == "db_encrypted" and not payload.service_account_json:
        raise HTTPException(status_code=400, detail="service_account_json_required_for_db_encrypted")
    if payload.secret_backend == "env" and not payload.env_key:
        raise HTTPException(status_code=400, detail="env_key_required_for_env_backend")

    source_connection_service.upsert_source_system(
        db,
        key="google_sheets",
        display_name="Google Sheets",
        description="Google Sheets source connector",
        capabilities={"introspection": True, "profiling": True},
    )

    try:
        secret_ref = secret_manager.create_secret_reference(
            db,
            tenant_id=user.tenant_id,
            workspace_id=workspace.id,
            created_by_user_id=user.id,
            name=payload.secret_name,
            secret_kind="source_credential",
            secret_value=payload.service_account_json,
            backend=payload.secret_backend,
            external_key=payload.env_key,
            metadata={"source_system": "google_sheets"},
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    connection = source_connection_service.create_connection(
        db,
        SourceConnectionCreate(
            tenant_id=str(user.tenant_id),
            workspace_id=str(workspace.id),
            source_system_key="google_sheets",
            name=payload.name,
            created_by_user_id=str(user.id),
            connection_config={"spreadsheet_id": payload.spreadsheet_id} if payload.spreadsheet_id else {},
            secret_reference_id=str(secret_ref.id),
        ),
    )
    _audit_source_change(
        db=db,
        user=user,
        workspace=workspace,
        request=request,
        action_type="source.connection.create",
        target_id=str(connection.id),
        metadata={"source_system": "google_sheets", "name": connection.name},
    )
    db.commit()
    return SourceConnectionOut(
        id=str(connection.id),
        name=connection.name,
        source_system_key="google_sheets",
        status=connection.status,
        file_name=None,
    )


@router.post("/bigquery/connections", response_model=SourceConnectionOut, dependencies=[workspace_manage_required])
def create_bigquery_connection(
    payload: BigQueryConnectionCreateIn,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> SourceConnectionOut:
    if payload.secret_backend == "db_encrypted" and not payload.service_account_json:
        raise HTTPException(status_code=400, detail="service_account_json_required_for_db_encrypted")
    if payload.secret_backend == "env" and not payload.env_key:
        raise HTTPException(status_code=400, detail="env_key_required_for_env_backend")

    source_connection_service.upsert_source_system(
        db,
        key="bigquery",
        display_name="BigQuery",
        description="Google BigQuery source connector",
        capabilities={"introspection": True, "profiling": "partial_scaffold"},
    )

    try:
        secret_ref = secret_manager.create_secret_reference(
            db,
            tenant_id=user.tenant_id,
            workspace_id=workspace.id,
            created_by_user_id=user.id,
            name=payload.secret_name,
            secret_kind="source_credential",
            secret_value=payload.service_account_json,
            backend=payload.secret_backend,
            external_key=payload.env_key,
            metadata={"source_system": "bigquery"},
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    connection = source_connection_service.create_connection(
        db,
        SourceConnectionCreate(
            tenant_id=str(user.tenant_id),
            workspace_id=str(workspace.id),
            source_system_key="bigquery",
            name=payload.name,
            created_by_user_id=str(user.id),
            connection_config={"project_id": payload.project_id, "location": payload.location},
            secret_reference_id=str(secret_ref.id),
        ),
    )
    _audit_source_change(
        db=db,
        user=user,
        workspace=workspace,
        request=request,
        action_type="source.connection.create",
        target_id=str(connection.id),
        metadata={"source_system": "bigquery", "name": connection.name},
    )
    db.commit()
    return SourceConnectionOut(
        id=str(connection.id),
        name=connection.name,
        source_system_key="bigquery",
        status=connection.status,
        file_name=None,
    )


@router.post("/snowflake/connections", response_model=SourceConnectionOut, dependencies=[workspace_manage_required])
def create_snowflake_connection(
    payload: SnowflakeConnectionCreateIn,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> SourceConnectionOut:
    if payload.secret_backend == "db_encrypted" and not payload.password:
        raise HTTPException(status_code=400, detail="password_required_for_db_encrypted")
    if payload.secret_backend == "env" and not payload.env_key:
        raise HTTPException(status_code=400, detail="env_key_required_for_env_backend")

    source_connection_service.upsert_source_system(
        db,
        key="snowflake",
        display_name="Snowflake",
        description="Snowflake source connector",
        capabilities={"introspection": True, "profiling": "partial_scaffold"},
    )

    try:
        secret_ref = secret_manager.create_secret_reference(
            db,
            tenant_id=user.tenant_id,
            workspace_id=workspace.id,
            created_by_user_id=user.id,
            name=payload.secret_name,
            secret_kind="source_credential",
            secret_value=payload.password,
            backend=payload.secret_backend,
            external_key=payload.env_key,
            metadata={"source_system": "snowflake"},
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    connection = source_connection_service.create_connection(
        db,
        SourceConnectionCreate(
            tenant_id=str(user.tenant_id),
            workspace_id=str(workspace.id),
            source_system_key="snowflake",
            name=payload.name,
            created_by_user_id=str(user.id),
            connection_config={
                "account": payload.account,
                "username": payload.username,
                "warehouse": payload.warehouse,
                "database": payload.database,
                "schema": payload.default_schema,
                "role": payload.role,
            },
            secret_reference_id=str(secret_ref.id),
        ),
    )
    _audit_source_change(
        db=db,
        user=user,
        workspace=workspace,
        request=request,
        action_type="source.connection.create",
        target_id=str(connection.id),
        metadata={"source_system": "snowflake", "name": connection.name},
    )
    db.commit()
    return SourceConnectionOut(
        id=str(connection.id),
        name=connection.name,
        source_system_key="snowflake",
        status=connection.status,
        file_name=None,
    )


@router.post("/spanner/connections", response_model=SourceConnectionOut, dependencies=[workspace_manage_required])
def create_spanner_connection(
    payload: SpannerConnectionCreateIn,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> SourceConnectionOut:
    if payload.secret_backend == "db_encrypted" and not payload.service_account_json:
        raise HTTPException(status_code=400, detail="service_account_json_required_for_db_encrypted")
    if payload.secret_backend == "env" and not payload.env_key:
        raise HTTPException(status_code=400, detail="env_key_required_for_env_backend")

    source_connection_service.upsert_source_system(
        db,
        key="spanner",
        display_name="Cloud Spanner",
        description="Google Cloud Spanner source connector",
        capabilities={"introspection": "scaffold", "profiling": "scaffold"},
    )

    try:
        secret_ref = secret_manager.create_secret_reference(
            db,
            tenant_id=user.tenant_id,
            workspace_id=workspace.id,
            created_by_user_id=user.id,
            name=payload.secret_name,
            secret_kind="source_credential",
            secret_value=payload.service_account_json,
            backend=payload.secret_backend,
            external_key=payload.env_key,
            metadata={"source_system": "spanner"},
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    connection = source_connection_service.create_connection(
        db,
        SourceConnectionCreate(
            tenant_id=str(user.tenant_id),
            workspace_id=str(workspace.id),
            source_system_key="spanner",
            name=payload.name,
            created_by_user_id=str(user.id),
            connection_config={
                "project_id": payload.project_id,
                "instance_id": payload.instance_id,
                "database_id": payload.database_id,
                "emulator_host": payload.emulator_host,
            },
            secret_reference_id=str(secret_ref.id),
        ),
    )
    _audit_source_change(
        db=db,
        user=user,
        workspace=workspace,
        request=request,
        action_type="source.connection.create",
        target_id=str(connection.id),
        metadata={"source_system": "spanner", "name": connection.name},
    )
    db.commit()
    return SourceConnectionOut(
        id=str(connection.id),
        name=connection.name,
        source_system_key="spanner",
        status=connection.status,
        file_name=None,
    )


@router.get("/{connection_id}/detail", response_model=SourceDetailOut, dependencies=[workspace_read_required])
def source_detail(
    connection_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> SourceDetailOut:
    connection = _resolve_source_connection(db, connection_id=connection_id, user=user, workspace=workspace)
    system = db.get(SourceSystem, connection.source_system_id)
    schemas = db.scalars(
        select(SourceSchema).where(SourceSchema.source_connection_id == connection.id).order_by(SourceSchema.name.asc())
    ).all()
    return SourceDetailOut(
        id=str(connection.id),
        name=connection.name,
        source_system_key=system.key if system else "unknown",
        status=connection.status,
        connection_config=redact_value(connection.connection_config_json)
        if isinstance(connection.connection_config_json, dict)
        else {},
        schemas=[schema.name for schema in schemas],
    )


@router.get(
    "/{connection_id}/schemas/{schema_name}/detail",
    response_model=SourceSchemaDetailOut,
    dependencies=[workspace_read_required],
)
def source_schema_detail(
    connection_id: str,
    schema_name: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> SourceSchemaDetailOut:
    _resolve_source_connection(db, connection_id=connection_id, user=user, workspace=workspace)
    schema = db.scalar(
        select(SourceSchema).where(
            SourceSchema.source_connection_id == UUID(connection_id),
            SourceSchema.name == schema_name,
        )
    )
    if schema is None:
        raise HTTPException(status_code=404, detail="schema_not_found")
    tables = db.scalars(
        select(SourceTable).where(SourceTable.source_schema_id == schema.id).order_by(SourceTable.name.asc())
    ).all()
    return SourceSchemaDetailOut(
        source_connection_id=connection_id,
        schema_name=schema_name,
        tables=[
            {
                "name": table.name,
                "row_count": table.row_count,
                "metadata": table.metadata_json or {},
            }
            for table in tables
        ],
    )


@router.get(
    "/{connection_id}/tables/{schema_name}/{table_name}/detail",
    response_model=SourceTableDetailOut,
    dependencies=[workspace_read_required],
)
def source_table_detail(
    connection_id: str,
    schema_name: str,
    table_name: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> SourceTableDetailOut:
    _resolve_source_connection(db, connection_id=connection_id, user=user, workspace=workspace)
    schema, table = _resolve_schema_table(
        db,
        connection_id=UUID(connection_id),
        schema_name=schema_name,
        table_name=table_name,
    )
    columns = db.scalars(
        select(SourceColumn)
        .where(SourceColumn.source_connection_id == UUID(connection_id), SourceColumn.source_table_id == table.id)
        .order_by(SourceColumn.ordinal_position.asc().nulls_last())
    ).all()
    profile = db.scalar(
        select(SourceProfile).where(
            SourceProfile.source_connection_id == UUID(connection_id),
            SourceProfile.source_table_id == table.id,
        )
    )
    return SourceTableDetailOut(
        source_connection_id=connection_id,
        schema_name=schema.name,
        table_name=table.name,
        row_count=table.row_count,
        columns=[
            {
                "name": column.name,
                "data_type": column.data_type,
                "is_nullable": column.is_nullable,
                "ordinal_position": column.ordinal_position,
                "metadata": column.metadata_json or {},
            }
            for column in columns
        ],
        profile=profile.profile_json if profile and isinstance(profile.profile_json, dict) else {},
        candidate_primary_keys=(
            table.metadata_json.get("candidate_primary_keys", [])
            if isinstance(table.metadata_json, dict)
            else []
        ),
    )


@router.get(
    "/{connection_id}/tables/{schema_name}/{table_name}/relationships",
    response_model=TableRelationshipsOut,
    dependencies=[workspace_read_required],
)
def source_table_relationships(
    connection_id: str,
    schema_name: str,
    table_name: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> TableRelationshipsOut:
    _resolve_source_connection(db, connection_id=connection_id, user=user, workspace=workspace)
    _, table = _resolve_schema_table(
        db,
        connection_id=UUID(connection_id),
        schema_name=schema_name,
        table_name=table_name,
    )
    rows = db.scalars(
        select(TableRelationship).where(
            TableRelationship.source_connection_id == UUID(connection_id),
            (TableRelationship.from_source_table_id == table.id) | (TableRelationship.to_source_table_id == table.id),
        )
    ).all()
    tables = {
        item.id: item
        for item in db.scalars(
            select(SourceTable).where(SourceTable.id.in_([row.from_source_table_id for row in rows] + [row.to_source_table_id for row in rows]))
        ).all()
    }
    return TableRelationshipsOut(
        source_connection_id=connection_id,
        schema_name=schema_name,
        table_name=table_name,
        relationships=[
            {
                "id": str(row.id),
                "from_table": tables.get(row.from_source_table_id).name if tables.get(row.from_source_table_id) else None,
                "from_column": row.from_column_name,
                "to_table": tables.get(row.to_source_table_id).name if tables.get(row.to_source_table_id) else None,
                "to_column": row.to_column_name,
                "relationship_type": row.relationship_type,
                "confidence_score": row.confidence_score,
                "inference_method": row.inference_method,
                "rationale": row.rationale,
                "review_status": row.review_status,
                "reviewed_by_user_id": str(row.reviewed_by_user_id) if row.reviewed_by_user_id else None,
                "reviewed_at": row.reviewed_at,
                "metadata": row.metadata_json or {},
                "notes": row.notes,
            }
            for row in rows
        ],
    )


@router.get(
    "/{connection_id}/tables/{schema_name}/{table_name}/sample-rows",
    response_model=SourceSampleRowsOut,
    dependencies=[workspace_read_required],
)
def source_table_sample_rows(
    connection_id: str,
    schema_name: str,
    table_name: str,
    limit: int = Query(default=20, ge=1, le=200),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> SourceSampleRowsOut:
    return sample_rows(
        connection_id=connection_id,
        schema_name=schema_name,
        table_name=table_name,
        limit=limit,
        db=db,
        user=user,
        workspace=workspace,
    )


@router.get(
    "/{connection_id}/tables/{schema_name}/{table_name}/profile",
    response_model=SourceProfileOut,
    dependencies=[workspace_read_required],
)
def source_table_profile(
    connection_id: str,
    schema_name: str,
    table_name: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> SourceProfileOut:
    return profiling_results(
        connection_id=connection_id,
        schema_name=schema_name,
        table_name=table_name,
        db=db,
        user=user,
        workspace=workspace,
    )


@router.get(
    "/{connection_id}/google-sheets/metadata",
    response_model=GoogleSheetsMetadataOut,
    dependencies=[workspace_read_required],
)
def google_sheets_metadata(
    connection_id: str,
    spreadsheet_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> GoogleSheetsMetadataOut:
    connection = _resolve_source_connection(db, connection_id=connection_id, user=user, workspace=workspace)
    system = db.get(SourceSystem, connection.source_system_id)
    if system is None or system.key != "google_sheets":
        raise HTTPException(status_code=400, detail="source_connection_is_not_google_sheets")

    connector = source_connection_service.get_connector(db, connection)
    config = source_connection_service.runtime_config(db, connection)
    if spreadsheet_id:
        config["spreadsheet_id"] = spreadsheet_id
    if not config.get("spreadsheet_id"):
        raise HTTPException(status_code=400, detail="spreadsheet_id_required")

    metadata = connector.fetch_spreadsheet_metadata(config=config)
    title = metadata.get("properties", {}).get("title") or "Untitled Spreadsheet"
    tabs = [
        sheet.get("properties", {}).get("title")
        for sheet in metadata.get("sheets", [])
        if sheet.get("properties", {}).get("title")
    ]
    if spreadsheet_id:
        connection.connection_config_json = {**(connection.connection_config_json or {}), "spreadsheet_id": spreadsheet_id}
        db.commit()
    return GoogleSheetsMetadataOut(spreadsheet_id=config["spreadsheet_id"], spreadsheet_title=title, tabs=tabs)


@router.post(
    "/{connection_id}/google-sheets/select-tab",
    response_model=SourceIntrospectOut,
    dependencies=[workspace_manage_required],
)
def google_sheets_select_tab(
    connection_id: str,
    payload: GoogleSheetsSelectTabIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> SourceIntrospectOut:
    connection = _resolve_source_connection(db, connection_id=connection_id, user=user, workspace=workspace)
    system = db.get(SourceSystem, connection.source_system_id)
    if system is None or system.key != "google_sheets":
        raise HTTPException(status_code=400, detail="source_connection_is_not_google_sheets")

    if payload.spreadsheet_id:
        connection.connection_config_json = {
            **(connection.connection_config_json or {}),
            "spreadsheet_id": payload.spreadsheet_id,
        }
        db.flush()

    normalized = source_connection_service.refresh_metadata(
        db,
        connection_id=connection_id,
        tenant_id=str(user.tenant_id),
        workspace_id=str(workspace.id),
        include_schemas=["public"],
        include_tables=[f"public.{payload.tab_name}"],
    )
    schema_intelligence_service.infer_for_connection(db, connection=connection)
    db.commit()
    return SourceIntrospectOut(
        source_connection_id=connection_id,
        ingested_schemas=len(normalized.schemas),
        ingested_tables=len(normalized.tables),
        ingested_columns=len(normalized.columns),
    )


@router.post("/{connection_id}/test", response_model=SourceTestConnectionOut, dependencies=[workspace_manage_required])
def test_source_connection(
    connection_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> SourceTestConnectionOut:
    result = source_connection_service.test_connection(
        db,
        connection_id=connection_id,
        tenant_id=str(user.tenant_id),
        workspace_id=str(workspace.id),
    )
    db.commit()
    return SourceTestConnectionOut(status=result.status, detail=result.detail, latency_ms=result.latency_ms)


@router.post("/{connection_id}/introspect", response_model=SourceIntrospectOut, dependencies=[workspace_manage_required])
def introspect_source(
    connection_id: str,
    payload: SourceIntrospectIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> SourceIntrospectOut:
    connection = _resolve_source_connection(db, connection_id=connection_id, user=user, workspace=workspace)
    normalized = source_connection_service.refresh_metadata(
        db,
        connection_id=connection_id,
        tenant_id=str(user.tenant_id),
        workspace_id=str(workspace.id),
        include_schemas=payload.include_schemas,
        include_tables=payload.include_tables,
    )
    schema_intelligence_service.infer_for_connection(db, connection=connection)
    db.commit()
    return SourceIntrospectOut(
        source_connection_id=connection_id,
        ingested_schemas=len(normalized.schemas),
        ingested_tables=len(normalized.tables),
        ingested_columns=len(normalized.columns),
    )


@router.post(
    "/{connection_id}/relationships/infer",
    response_model=RelationshipInferenceOut,
    dependencies=[workspace_manage_required],
)
def infer_relationships(
    connection_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> RelationshipInferenceOut:
    connection = _resolve_source_connection(db, connection_id=connection_id, user=user, workspace=workspace)
    result = schema_intelligence_service.infer_for_connection(db, connection=connection)
    db.commit()
    return RelationshipInferenceOut(
        source_connection_id=connection_id,
        table_count=result.table_count,
        candidate_primary_keys=result.candidate_primary_keys,
        candidate_foreign_keys=result.candidate_foreign_keys,
        relationships_created=result.relationships_created,
    )


@router.put(
    "/{connection_id}/relationships/{relationship_id}",
    response_model=TableRelationshipsOut,
    dependencies=[workspace_manage_required],
)
def review_or_edit_relationship(
    connection_id: str,
    relationship_id: str,
    payload: RelationshipReviewUpdateIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> TableRelationshipsOut:
    _resolve_source_connection(db, connection_id=connection_id, user=user, workspace=workspace)
    relationship = db.scalar(
        select(TableRelationship).where(
            TableRelationship.id == UUID(relationship_id),
            TableRelationship.source_connection_id == UUID(connection_id),
        )
    )
    if relationship is None:
        raise HTTPException(status_code=404, detail="relationship_not_found")

    if payload.review_status is not None:
        relationship.review_status = payload.review_status
        relationship.reviewed_by_user_id = user.id
        relationship.reviewed_at = datetime.now(UTC).isoformat()
    if payload.relationship_type is not None:
        relationship.relationship_type = payload.relationship_type
    if payload.confidence_score is not None:
        relationship.confidence_score = payload.confidence_score
    if payload.rationale is not None:
        relationship.rationale = payload.rationale
    if payload.notes is not None:
        relationship.notes = payload.notes

    write_audit_log(
        db,
        tenant_id=user.tenant_id,
        workspace_id=workspace.id,
        actor_user_id=user.id,
        action_type="source.relationship.review",
        target_type="table_relationship",
        target_id=str(relationship.id),
        metadata={
            "review_status": relationship.review_status,
            "relationship_type": relationship.relationship_type,
            "confidence_score": relationship.confidence_score,
        },
    )
    db.commit()

    source_table = db.get(SourceTable, relationship.from_source_table_id)
    schema = db.get(SourceSchema, source_table.source_schema_id) if source_table else None
    if source_table is None or schema is None:
        raise HTTPException(status_code=404, detail="relationship_source_table_not_found")
    return source_table_relationships(
        connection_id=connection_id,
        schema_name=schema.name,
        table_name=source_table.name,
        db=db,
        user=user,
        workspace=workspace,
    )


@router.get("/{connection_id}/schemas", response_model=SourceSchemaListOut, dependencies=[workspace_read_required])
def list_connection_schemas(
    connection_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> SourceSchemaListOut:
    _resolve_source_connection(db, connection_id=connection_id, user=user, workspace=workspace)
    rows = db.scalars(
        select(SourceSchema).where(SourceSchema.source_connection_id == UUID(connection_id)).order_by(SourceSchema.name.asc())
    ).all()
    return SourceSchemaListOut(schemas=[row.name for row in rows])


@router.get("/{connection_id}/tables", response_model=SourceTableListOut, dependencies=[workspace_read_required])
def list_connection_tables(
    connection_id: str,
    schema_name: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> SourceTableListOut:
    _resolve_source_connection(db, connection_id=connection_id, user=user, workspace=workspace)
    schema = db.scalar(
        select(SourceSchema).where(
            SourceSchema.source_connection_id == UUID(connection_id),
            SourceSchema.name == schema_name,
        )
    )
    if schema is None:
        raise HTTPException(status_code=404, detail="schema_not_found")
    rows = db.scalars(
        select(SourceTable).where(SourceTable.source_schema_id == schema.id).order_by(SourceTable.name.asc())
    ).all()
    return SourceTableListOut(schema_name=schema_name, tables=[row.name for row in rows])


@router.get("/{connection_id}/columns", response_model=SourceColumnListOut, dependencies=[workspace_read_required])
def list_connection_columns(
    connection_id: str,
    schema_name: str,
    table_name: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> SourceColumnListOut:
    _resolve_source_connection(db, connection_id=connection_id, user=user, workspace=workspace)
    schema = db.scalar(
        select(SourceSchema).where(
            SourceSchema.source_connection_id == UUID(connection_id),
            SourceSchema.name == schema_name,
        )
    )
    if schema is None:
        raise HTTPException(status_code=404, detail="schema_not_found")
    table = db.scalar(
        select(SourceTable).where(
            SourceTable.source_connection_id == UUID(connection_id),
            SourceTable.source_schema_id == schema.id,
            SourceTable.name == table_name,
        )
    )
    if table is None:
        raise HTTPException(status_code=404, detail="table_not_found")
    rows = db.scalars(
        select(SourceColumn)
        .where(SourceColumn.source_connection_id == UUID(connection_id), SourceColumn.source_table_id == table.id)
        .order_by(SourceColumn.ordinal_position.asc().nulls_last())
    ).all()
    return SourceColumnListOut(
        schema_name=schema_name,
        table_name=table_name,
        columns=[
            {
                "name": row.name,
                "data_type": row.data_type,
                "is_nullable": row.is_nullable,
                "ordinal_position": row.ordinal_position,
                "metadata": row.metadata_json or {},
            }
            for row in rows
        ],
    )


@router.get("/{connection_id}/schema", response_model=SourceSchemaOut, dependencies=[workspace_read_required])
def inspect_schema(
    connection_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> SourceSchemaOut:
    _resolve_source_connection(db, connection_id=connection_id, user=user, workspace=workspace)
    schema, table = _resolve_schema_table(db, connection_id=UUID(connection_id), schema_name=None, table_name=None)
    columns = db.scalars(
        select(SourceColumn)
        .where(SourceColumn.source_connection_id == UUID(connection_id), SourceColumn.source_table_id == table.id)
        .order_by(SourceColumn.ordinal_position.asc().nulls_last())
    ).all()
    return SourceSchemaOut(
        schema_name=schema.name,
        table_name=table.name,
        columns=[
            {
                "name": item.name,
                "data_type": item.data_type,
                "is_nullable": item.is_nullable,
                "ordinal_position": item.ordinal_position,
                "metadata": item.metadata_json or {},
            }
            for item in columns
        ],
    )


@router.get("/{connection_id}/sample-rows", response_model=SourceSampleRowsOut, dependencies=[workspace_read_required])
def sample_rows(
    connection_id: str,
    schema_name: str | None = Query(default=None),
    table_name: str | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=200),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> SourceSampleRowsOut:
    connection = _resolve_source_connection(db, connection_id=connection_id, user=user, workspace=workspace)
    schema, table = _resolve_schema_table(
        db,
        connection_id=UUID(connection_id),
        schema_name=schema_name,
        table_name=table_name,
    )
    connector = source_connection_service.get_connector(db, connection)
    rows = connector.fetch_sample_rows(
        config=source_connection_service.runtime_config(db, connection),
        schema_name=schema.name,
        table_name=table.name,
        limit=limit,
    )
    return SourceSampleRowsOut(schema_name=schema.name, table_name=table.name, rows=rows)


@router.get("/{connection_id}/profile", response_model=SourceProfileOut, dependencies=[workspace_read_required])
def profiling_results(
    connection_id: str,
    schema_name: str | None = Query(default=None),
    table_name: str | None = Query(default=None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
) -> SourceProfileOut:
    connection = _resolve_source_connection(db, connection_id=connection_id, user=user, workspace=workspace)
    schema, table = _resolve_schema_table(
        db,
        connection_id=UUID(connection_id),
        schema_name=schema_name,
        table_name=table_name,
    )
    profile = db.scalar(
        select(SourceProfile).where(
            SourceProfile.source_connection_id == UUID(connection_id),
            SourceProfile.source_table_id == table.id,
        )
    )
    if profile is None:
        connector = source_connection_service.get_connector(db, connection)
        profile_summary = connector.profiling_summary(
            config=source_connection_service.runtime_config(db, connection),
            schema_name=schema.name,
            table_name=table.name,
        )
        return SourceProfileOut(schema_name=schema.name, table_name=table.name, profile=profile_summary.summary)
    return SourceProfileOut(schema_name=schema.name, table_name=table.name, profile=profile.profile_json or {})
