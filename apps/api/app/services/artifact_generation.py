from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.artifacts import artifact_storage_manager
from app.core.observability import log_event, service_boundary
from app.db.models import (
    PipelineArtifactBundle,
    PipelineArtifactFile,
    PipelinePlan,
    SourceConnection,
    SourceSystem,
)
from app.schemas.pipeline import PipelinePlanStructuredOut


@dataclass(slots=True)
class ArtifactGenerateRequest:
    tenant_id: str
    workspace_id: str
    actor_user_id: str | None
    pipeline_plan_id: str
    target_format: str = "generic_sql_dbt"
    storage_backend: str = "local_fs"
    metadata: dict[str, Any] = field(default_factory=dict)


class ArtifactGenerationService:
    SUPPORTED_SOURCE_SYSTEMS = {"csv", "postgres"}
    SUPPORTED_TARGET_FORMATS = {
        "postgresql_dbt",
        "generic_sql_dbt",
        "snowflake_dbt",
        "bigquery_dbt",
        "redshift_dbt",
        "databricks_dbt",
    }
    _logger = logging.getLogger(__name__)

    def generate(self, db: Session, payload: ArtifactGenerateRequest) -> PipelineArtifactBundle:
        with service_boundary(
            self._logger,
            service="artifact_generation",
            operation="generate",
            workspace_id=payload.workspace_id,
            pipeline_plan_id=payload.pipeline_plan_id,
            target_format=payload.target_format,
        ):
            plan = db.get(PipelinePlan, UUID(payload.pipeline_plan_id))
            if plan is None:
                raise ValueError("pipeline_plan_not_found")
            if str(plan.tenant_id) != payload.tenant_id or str(plan.workspace_id) != payload.workspace_id:
                raise ValueError("pipeline_plan_access_denied")
            if payload.target_format not in self.SUPPORTED_TARGET_FORMATS:
                raise ValueError("artifact_generation_target_not_supported")

            source_snapshot = plan.metadata_json.get("source_metadata_snapshot", {}) if isinstance(plan.metadata_json, dict) else {}
            source_connection_ids = source_snapshot.get("connections", []) if isinstance(source_snapshot, dict) else []
            self._validate_sources(db, source_connection_ids, payload)

            structured = PipelinePlanStructuredOut.model_validate(plan.plan_json)
            project_name = self._project_name_from_plan(plan)

            files = self._build_artifact_files(
                plan=structured,
                source_snapshot=source_snapshot,
                project_name=project_name,
                target_format=payload.target_format,
            )

            bundle = PipelineArtifactBundle(
                tenant_id=UUID(payload.tenant_id),
                workspace_id=UUID(payload.workspace_id),
                actor_user_id=UUID(payload.actor_user_id) if payload.actor_user_id else None,
                pipeline_plan_id=plan.id,
                target_format=payload.target_format,
                storage_backend=payload.storage_backend,
                status="generated",
                metadata_json={
                    **payload.metadata,
                    "file_count": len(files),
                    "source_connection_ids": source_connection_ids,
                },
            )
            db.add(bundle)
            db.flush()

            backend = artifact_storage_manager.get(payload.storage_backend)
            for relative_path, artifact_type, content in files:
                storage_uri = backend.write_text(bundle_id=str(bundle.id), relative_path=relative_path, content=content)
                db.add(
                    PipelineArtifactFile(
                        bundle_id=bundle.id,
                        relative_path=relative_path,
                        artifact_type=artifact_type,
                        content_text=content,
                        content_sha256=hashlib.sha256(content.encode("utf-8")).hexdigest(),
                        byte_size=len(content.encode("utf-8")),
                        storage_uri=storage_uri,
                        metadata_json={},
                    )
                )

            db.flush()
            bundle.storage_prefix = str(bundle.id)
            db.flush()
            log_event(
                self._logger,
                "artifact_generation.completed",
                bundle_id=str(bundle.id),
                pipeline_plan_id=str(plan.id),
                file_count=len(files),
                target_format=payload.target_format,
            )
            return bundle

    def _validate_sources(self, db: Session, source_connection_ids: list[str], payload: ArtifactGenerateRequest) -> None:
        if not source_connection_ids:
            return
        uuids = [UUID(item) for item in source_connection_ids]
        connections = db.scalars(
            select(SourceConnection).where(
                SourceConnection.id.in_(uuids),
                SourceConnection.tenant_id == UUID(payload.tenant_id),
                SourceConnection.workspace_id == UUID(payload.workspace_id),
            )
        ).all()
        systems = {
            row.id: row
            for row in db.scalars(
                select(SourceSystem).where(SourceSystem.id.in_([item.source_system_id for item in connections]))
            ).all()
        }
        for connection in connections:
            system = systems.get(connection.source_system_id)
            if system is None or system.key not in self.SUPPORTED_SOURCE_SYSTEMS:
                raise ValueError("artifact_generation_source_not_supported")

    @staticmethod
    def _project_name_from_plan(plan: PipelinePlan) -> str:
        meta = plan.metadata_json if isinstance(plan.metadata_json, dict) else {}
        source = meta.get("source_metadata_snapshot") if isinstance(meta.get("source_metadata_snapshot"), dict) else {}
        tables = source.get("tables") if isinstance(source.get("tables"), list) else []
        if tables and isinstance(tables[0], dict):
            first = tables[0].get("table")
            if isinstance(first, str) and first.strip():
                return f"aidpg_{first.strip().lower()}"
        return "aidpg_pipeline"

    def _build_artifact_files(
        self,
        *,
        plan: PipelinePlanStructuredOut,
        source_snapshot: dict[str, Any],
        project_name: str,
        target_format: str,
    ) -> list[tuple[str, str, str]]:
        source_tables = plan.source_tables or [
            f"{item.get('schema', 'public')}.{item.get('table')}"
            for item in source_snapshot.get("tables", [])
            if isinstance(item, dict) and item.get("table")
        ]

        table_names = [item.split(".")[-1] for item in source_tables if isinstance(item, str)]
        unique_table_names = []
        for name in table_names:
            if name not in unique_table_names:
                unique_table_names.append(name)

        staging_models = [
            (f"models/staging/stg_{name}.sql", self._staging_sql(name, target_format=target_format))
            for name in unique_table_names
        ]
        intermediate_models = [
            (f"models/intermediate/int_{name}.sql", self._intermediate_sql(name, target_format=target_format))
            for name in unique_table_names
        ]

        fact_names = [self._normalize_model_name(item, prefix="fct_") for item in plan.candidate_fact_tables] or [
            f"fct_{unique_table_names[0]}" if unique_table_names else "fct_events"
        ]
        dim_names = [self._normalize_model_name(item, prefix="dim_") for item in plan.candidate_dimension_tables] or [
            f"dim_{unique_table_names[0]}" if unique_table_names else "dim_entities"
        ]

        mart_models: list[tuple[str, str]] = []
        for fact in fact_names:
            mart_models.append((f"models/marts/{fact}.sql", self._mart_sql(fact, unique_table_names, target_format=target_format)))
        for dim in dim_names:
            mart_models.append((f"models/marts/{dim}.sql", self._mart_sql(dim, unique_table_names, target_format=target_format)))

        lineage = {
            "nodes": list(dict.fromkeys(plan.dependency_order + [path.split("/")[-1].replace(".sql", "") for path, _ in staging_models + intermediate_models + mart_models])),
            "edges": [
                {"from": plan.dependency_order[idx], "to": plan.dependency_order[idx + 1]}
                for idx in range(len(plan.dependency_order) - 1)
            ],
        }

        profile_summary = {
            "source_tables": source_snapshot.get("tables", []),
            "quality_rule_count": len(plan.data_quality_rules),
            "target_modeling_approach": plan.target_modeling_approach,
        }

        docs_markdown = self._docs_md(plan)
        project_readme = self._project_readme(plan, project_name, target_format)

        files: list[tuple[str, str, str]] = [
            ("README.md", "project_readme", project_readme),
            ("docs/pipeline_plan.md", "docs_markdown", docs_markdown),
            ("dbt_project.yml", "dbt_project", self._dbt_project_yml(project_name, target_format=target_format)),
            ("profiles/profiles.yml.template", "dbt_profile_template", self._dbt_profile_template(project_name, target_format=target_format)),
            ("models/sources.yml", "sources_yml", self._sources_yml(unique_table_names)),
            ("models/schema.yml", "schema_yml", self._schema_yml(fact_names, dim_names, plan.data_quality_rules)),
            ("lineage.json", "lineage_json", json.dumps(lineage, indent=2)),
            ("assumptions.json", "assumptions_json", json.dumps(plan.assumptions, indent=2)),
            ("profile_summary.json", "profile_summary_json", json.dumps(profile_summary, indent=2)),
        ]
        files.extend((path, "staging_sql", content) for path, content in staging_models)
        files.extend((path, "intermediate_sql", content) for path, content in intermediate_models)
        files.extend((path, "mart_sql", content) for path, content in mart_models)
        return files

    @staticmethod
    def _staging_sql(table: str, *, target_format: str) -> str:
        if target_format == "bigquery_dbt":
            return (
                "{{ config(materialized='view') }}\n\n"
                f"select\n"
                f"  *,\n"
                f"  SAFE_CAST(order_date as timestamp) as order_date_ts\n"
                f"from {{{{ source('raw', '{table}') }}}}\n"
            )
        if target_format == "snowflake_dbt":
            return (
                "{{ config(materialized='view') }}\n\n"
                f"select\n"
                f"  *,\n"
                f"  try_to_timestamp_ntz(order_date) as order_date_ts\n"
                f"from {{{{ source('raw', '{table}') }}}}\n"
            )
        if target_format == "redshift_dbt":
            return (
                "{{ config(materialized='view') }}\n\n"
                f"select\n"
                f"  *,\n"
                f"  cast(order_date as timestamp) as order_date_ts\n"
                f"from {{{{ source('raw', '{table}') }}}}\n"
            )
        if target_format == "databricks_dbt":
            return (
                "{{ config(materialized='view') }}\n\n"
                f"select\n"
                f"  *,\n"
                f"  to_timestamp(order_date) as order_date_ts\n"
                f"from {{{{ source('raw', '{table}') }}}}\n"
            )
        return (
            "{{ config(materialized='view') }}\n\n"
            f"select *\nfrom {{{{ source('raw', '{table}') }}}}\n"
        )

    @staticmethod
    def _intermediate_sql(table: str, *, target_format: str) -> str:
        extra_col = "current_timestamp() as transformed_at"
        if target_format == "snowflake_dbt":
            extra_col = "current_timestamp()::timestamp_ntz as transformed_at"
        return (
            "{{ config(materialized='view') }}\n\n"
            f"select\n"
            f"  *,\n"
            f"  {extra_col}\n"
            f"from {{{{ ref('stg_{table}') }}}}\n"
        )

    @staticmethod
    def _mart_sql(model_name: str, tables: list[str], *, target_format: str) -> str:
        ref_table = tables[0] if tables else "events"
        config_line = "{{ config(materialized='table') }}"
        if target_format == "redshift_dbt":
            config_line = "{{ config(materialized='table', dist='customer_id', sort='order_date_ts') }}"
        elif target_format == "databricks_dbt":
            config_line = "{{ config(materialized='table', file_format='delta') }}"
        return (
            f"{config_line}\n\n"
            f"select *\nfrom {{{{ ref('int_{ref_table}') }}}}\n"
        )

    @staticmethod
    def _dbt_project_yml(project_name: str, *, target_format: str) -> str:
        profile = "default"
        if target_format == "snowflake_dbt":
            profile = "snowflake"
        elif target_format == "bigquery_dbt":
            profile = "bigquery"
        elif target_format == "redshift_dbt":
            profile = "redshift"
        elif target_format == "databricks_dbt":
            profile = "databricks"
        return (
            f"name: '{project_name}'\n"
            "version: '1.0.0'\n"
            "config-version: 2\n\n"
            f"profile: '{profile}'\n\n"
            "model-paths: ['models']\n"
            "analysis-paths: ['analysis']\n"
            "test-paths: ['tests']\n"
            "seed-paths: ['seeds']\n"
            "macro-paths: ['macros']\n"
            "snapshot-paths: ['snapshots']\n\n"
            "models:\n"
            f"  {project_name}:\n"
            "    staging:\n"
            "      +materialized: view\n"
            "    intermediate:\n"
            "      +materialized: view\n"
            "    marts:\n"
            "      +materialized: table\n"
        )

    @staticmethod
    def _dbt_profile_template(project_name: str, *, target_format: str) -> str:
        if target_format == "snowflake_dbt":
            return (
                "snowflake:\n"
                "  target: dev\n"
                "  outputs:\n"
                "    dev:\n"
                "      type: snowflake\n"
                "      account: '{{ env_var(\"SNOWFLAKE_ACCOUNT\") }}'\n"
                "      user: '{{ env_var(\"SNOWFLAKE_USER\") }}'\n"
                "      password: '{{ env_var(\"SNOWFLAKE_PASSWORD\") }}'\n"
                "      role: '{{ env_var(\"SNOWFLAKE_ROLE\", \"SYSADMIN\") }}'\n"
                "      database: '{{ env_var(\"SNOWFLAKE_DATABASE\") }}'\n"
                "      warehouse: '{{ env_var(\"SNOWFLAKE_WAREHOUSE\") }}'\n"
                "      schema: analytics\n"
                "      threads: 4\n"
            )
        if target_format == "bigquery_dbt":
            return (
                "bigquery:\n"
                "  target: dev\n"
                "  outputs:\n"
                "    dev:\n"
                "      type: bigquery\n"
                "      method: service-account-json\n"
                "      project: '{{ env_var(\"BIGQUERY_PROJECT\") }}'\n"
                "      dataset: analytics\n"
                "      threads: 4\n"
                "      keyfile_json: '{{ env_var(\"BIGQUERY_KEYFILE_JSON\") }}'\n"
                "      location: '{{ env_var(\"BIGQUERY_LOCATION\", \"US\") }}'\n"
            )
        if target_format == "redshift_dbt":
            return (
                "redshift:\n"
                "  target: dev\n"
                "  outputs:\n"
                "    dev:\n"
                "      type: redshift\n"
                "      host: '{{ env_var(\"REDSHIFT_HOST\") }}'\n"
                "      user: '{{ env_var(\"REDSHIFT_USER\") }}'\n"
                "      password: '{{ env_var(\"REDSHIFT_PASSWORD\") }}'\n"
                "      port: '{{ env_var(\"REDSHIFT_PORT\", \"5439\") }}'\n"
                "      dbname: '{{ env_var(\"REDSHIFT_DB\") }}'\n"
                "      schema: analytics\n"
                "      threads: 4\n"
            )
        if target_format == "databricks_dbt":
            return (
                "databricks:\n"
                "  target: dev\n"
                "  outputs:\n"
                "    dev:\n"
                "      type: databricks\n"
                "      host: '{{ env_var(\"DATABRICKS_HOST\") }}'\n"
                "      http_path: '{{ env_var(\"DATABRICKS_HTTP_PATH\") }}'\n"
                "      token: '{{ env_var(\"DATABRICKS_TOKEN\") }}'\n"
                "      catalog: '{{ env_var(\"DATABRICKS_CATALOG\", \"main\") }}'\n"
                "      schema: analytics\n"
                "      threads: 4\n"
            )
        if target_format == "postgresql_dbt":
            return (
                "default:\n"
                "  target: dev\n"
                "  outputs:\n"
                "    dev:\n"
                "      type: postgres\n"
                "      host: '{{ env_var(\"POSTGRES_HOST\") }}'\n"
                "      user: '{{ env_var(\"POSTGRES_USER\") }}'\n"
                "      password: '{{ env_var(\"POSTGRES_PASSWORD\") }}'\n"
                "      port: '{{ env_var(\"POSTGRES_PORT\", \"5432\") }}'\n"
                "      dbname: '{{ env_var(\"POSTGRES_DB\") }}'\n"
                "      schema: analytics\n"
                "      threads: 4\n"
            )
        return (
            f"{project_name}:\n"
            "  target: dev\n"
            "  outputs:\n"
            "    dev:\n"
            "      type: postgres\n"
            "      host: '{{ env_var(\"DB_HOST\", \"localhost\") }}'\n"
            "      user: '{{ env_var(\"DB_USER\", \"postgres\") }}'\n"
            "      password: '{{ env_var(\"DB_PASSWORD\", \"postgres\") }}'\n"
            "      port: '{{ env_var(\"DB_PORT\", \"5432\") }}'\n"
            "      dbname: '{{ env_var(\"DB_NAME\", \"aidpg\") }}'\n"
            "      schema: analytics\n"
            "      threads: 4\n"
        )

    @staticmethod
    def _sources_yml(tables: list[str]) -> str:
        table_entries = "\n".join([f"      - name: {table}" for table in tables]) or "      - name: events"
        return (
            "version: 2\n\n"
            "sources:\n"
            "  - name: raw\n"
            "    schema: public\n"
            "    tables:\n"
            f"{table_entries}\n"
        )

    @staticmethod
    def _schema_yml(facts: list[str], dims: list[str], quality_rules: list[str]) -> str:
        models = facts + dims
        if not models:
            models = ["fct_events"]
        model_entries = []
        for model in models:
            tests = ["not_null"]
            if "id" in model:
                tests.append("unique")
            model_entries.append(
                "  - name: " + model + "\n"
                "    columns:\n"
                "      - name: id\n"
                "        tests:\n"
                + "\n".join([f"          - {test}" for test in tests])
            )
        quality_comment = "\n".join([f"# - {rule}" for rule in quality_rules])
        return "version: 2\n\nmodels:\n" + "\n".join(model_entries) + ("\n\n# Data quality rules\n" + quality_comment if quality_comment else "") + "\n"

    @staticmethod
    def _docs_md(plan: PipelinePlanStructuredOut) -> str:
        layers = "\n".join([f"- {item.get('layer')}: {item.get('description')}" for item in plan.layer_design])
        return (
            "# Pipeline Documentation\n\n"
            f"## Summary\n{plan.summary}\n\n"
            "## Assumptions\n"
            + "\n".join([f"- {item}" for item in plan.assumptions])
            + "\n\n## Layer Design\n"
            + layers
            + "\n\n## Data Quality Rules\n"
            + "\n".join([f"- {item}" for item in plan.data_quality_rules])
            + "\n"
        )

    @staticmethod
    def _project_readme(plan: PipelinePlanStructuredOut, project_name: str, target_format: str) -> str:
        return (
            f"# {project_name}\n\n"
            "Generated by AI Data Pipeline Generator artifact service.\n\n"
            f"Target format: `{target_format}`\n\n"
            "## Plan Summary\n"
            f"{plan.summary}\n\n"
            "## Candidate Fact Tables\n"
            + "\n".join([f"- {item}" for item in plan.candidate_fact_tables])
            + "\n\n## Candidate Dimension Tables\n"
            + "\n".join([f"- {item}" for item in plan.candidate_dimension_tables])
            + "\n"
        )

    @staticmethod
    def _normalize_model_name(name: str, *, prefix: str) -> str:
        cleaned = "".join(ch.lower() if ch.isalnum() else "_" for ch in name).strip("_")
        if not cleaned:
            cleaned = prefix.strip("_")
        if cleaned.startswith(prefix):
            return cleaned
        return f"{prefix}{cleaned}"


artifact_generation_service = ArtifactGenerationService()
