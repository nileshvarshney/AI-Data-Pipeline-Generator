from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import (
    LLMModel,
    LLMProviderConfig,
    PipelinePlan,
    PromptExecution,
    PipelineRequirementIntake,
    SourceColumn,
    SourceConnection,
    SourceProfile,
    SourceSchema,
    SourceTable,
    TableRelationship,
    WorkspaceAllowedModel,
    WorkspaceSetting,
)
from app.core.observability import log_event, service_boundary
from app.llm.execution import prompt_execution_service
from app.schemas.pipeline import PipelinePlanStructuredOut


@dataclass(slots=True)
class PipelinePlanGenerate:
    tenant_id: str
    workspace_id: str
    actor_user_id: str | None
    requirement_text: str
    requirement_intake_id: str | None = None
    comparison_session_id: str | None = None
    selected_source_connection_ids: list[str] = field(default_factory=list)
    selected_tables: list[str] = field(default_factory=list)
    provider_config_id: str | None = None
    model_name: str | None = None
    max_output_tokens: int | None = 1800
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class PipelinePlanResult:
    plan: PipelinePlan
    structured: PipelinePlanStructuredOut
    execution: PromptExecution


class PipelinePlanningService:
    MODEL_GOVERNANCE_KEY = "model_governance"
    _logger = logging.getLogger(__name__)

    def generate_plan(self, db: Session, payload: PipelinePlanGenerate) -> PipelinePlanResult:
        with service_boundary(
            self._logger,
            service="pipeline_planning",
            operation="generate_plan",
            workspace_id=payload.workspace_id,
        ):
            intake = self._resolve_intake(db, payload)

            attempts = self._resolve_generation_attempts(db, payload, intake=intake)
            source_metadata = self._collect_source_metadata(db, payload, intake=intake)

            prompt = self._build_prompt(payload=payload, intake=intake, source_metadata=source_metadata)
            response = None
            execution = None
            used_provider_config_id = None
            used_model_name = None
            used_llm_model_id = None
            last_error: Exception | None = None

            for index, (provider_config_id, model_name, llm_model_id, routed_via) in enumerate(attempts):
                try:
                    response, execution = prompt_execution_service.execute_structured_generate_with_execution(
                        db,
                        tenant_id=payload.tenant_id,
                        workspace_id=payload.workspace_id,
                        actor_user_id=payload.actor_user_id,
                        provider_config_id=provider_config_id,
                        model_name=model_name,
                        prompt=prompt,
                        json_schema=PipelinePlanStructuredOut.model_json_schema(),
                        max_output_tokens=payload.max_output_tokens,
                        metadata={
                            **payload.metadata,
                            "source": "pipeline_planning",
                            "requirement_intake_id": payload.requirement_intake_id,
                            "source_connection_ids": [str(item) for item in source_metadata["connections"]],
                            "selected_tables": source_metadata["selected_tables"],
                            "routing_mode": routed_via,
                            "fallback_used": index > 0,
                            "attempt_index": index,
                        },
                    )
                    used_provider_config_id = provider_config_id
                    used_model_name = model_name
                    used_llm_model_id = llm_model_id
                    if index > 0:
                        log_event(
                            self._logger,
                            "pipeline_planning.fallback_used",
                            provider_config_id=provider_config_id,
                            model_name=model_name,
                            attempt_index=index,
                        )
                    break
                except Exception as exc:  # noqa: BLE001
                    last_error = exc
                    continue

            if response is None or execution is None or used_provider_config_id is None or used_model_name is None:
                raise ValueError(str(last_error or "pipeline_planning_generation_failed"))

            structured = PipelinePlanStructuredOut.model_validate_json(response.output_text)

            plan = PipelinePlan(
                tenant_id=UUID(payload.tenant_id),
                workspace_id=UUID(payload.workspace_id),
                actor_user_id=UUID(payload.actor_user_id) if payload.actor_user_id else None,
                requirement_intake_id=intake.id if intake else None,
                comparison_session_id=UUID(payload.comparison_session_id) if payload.comparison_session_id else None,
                prompt_execution_id=execution.id,
                provider_config_id=UUID(used_provider_config_id),
                llm_model_id=used_llm_model_id,
                requirement_text=payload.requirement_text,
                plan_json=structured.model_dump(mode="json"),
                status="generated",
                metadata_json={
                    **payload.metadata,
                    "source_metadata_snapshot": source_metadata,
                    "fallback_used": len(attempts) > 1 and attempts[0][1] != used_model_name,
                    "attempt_count": len(attempts),
                },
            )
            db.add(plan)
            db.flush()

            log_event(
                self._logger,
                "pipeline_planning.generated",
                pipeline_plan_id=str(plan.id),
                prompt_execution_id=str(execution.id),
                provider_config_id=used_provider_config_id,
                model_name=used_model_name,
                source_table_count=len(source_metadata.get("tables", [])),
            )
            return PipelinePlanResult(plan=plan, structured=structured, execution=execution)

    def _resolve_generation_attempts(
        self,
        db: Session,
        payload: PipelinePlanGenerate,
        *,
        intake: PipelineRequirementIntake | None,
    ) -> list[tuple[str, str, UUID | None, str]]:
        governance = self._load_governance(db, workspace_id=payload.workspace_id)
        capability_tags = []
        if isinstance(payload.metadata, dict):
            raw_tags = payload.metadata.get("capability_tags")
            if isinstance(raw_tags, list):
                capability_tags = [str(item) for item in raw_tags if isinstance(item, str)]

        provider_config_id = payload.provider_config_id
        model_name = payload.model_name
        llm_model_id: UUID | None = None
        routed_via = "manual"

        if not provider_config_id and intake and intake.selected_provider_config_id:
            provider_config_id = str(intake.selected_provider_config_id)
        if not model_name and intake and intake.selected_llm_model_id:
            llm_model = db.get(LLMModel, intake.selected_llm_model_id)
            if llm_model is not None:
                model_name = llm_model.model_name
                llm_model_id = llm_model.id

        if not provider_config_id and governance.get("routing_mode") == "auto":
            auto_target = self._auto_select_model_by_capabilities(
                db,
                tenant_id=payload.tenant_id,
                workspace_id=payload.workspace_id,
                capability_tags=capability_tags,
                governance=governance,
            )
            if auto_target is not None:
                provider_config_id, model_name, llm_model_id = auto_target
                routed_via = "auto_placeholder"

        if not provider_config_id or not model_name:
            provider_config_id, model_name, llm_model_id = self._resolve_model_target(db, payload, intake=intake)

        attempts: list[tuple[str, str, UUID | None, str]] = [(provider_config_id, model_name, llm_model_id, routed_via)]
        attempts.extend(self._fallback_chain_attempts(db, payload=payload, governance=governance))
        seen = set()
        deduped = []
        for item in attempts:
            key = (item[0], item[1])
            if key in seen:
                continue
            seen.add(key)
            deduped.append(item)
        return deduped

    def _load_governance(self, db: Session, *, workspace_id: str) -> dict[str, Any]:
        setting = db.scalar(
            select(WorkspaceSetting).where(
                WorkspaceSetting.workspace_id == UUID(workspace_id),
                WorkspaceSetting.key == self.MODEL_GOVERNANCE_KEY,
            )
        )
        return setting.value_json if setting and isinstance(setting.value_json, dict) else {}

    def _fallback_chain_attempts(
        self,
        db: Session,
        *,
        payload: PipelinePlanGenerate,
        governance: dict[str, Any],
    ) -> list[tuple[str, str, UUID | None, str]]:
        rows = governance.get("fallback_chain", [])
        if not isinstance(rows, list):
            return []
        attempts: list[tuple[str, str, UUID | None, str]] = []
        for item in rows:
            if not isinstance(item, dict):
                continue
            model_id = item.get("llm_model_id")
            if not model_id:
                continue
            try:
                model_uuid = UUID(str(model_id))
            except ValueError:
                continue
            llm_model = db.get(LLMModel, model_uuid)
            if llm_model is None or not llm_model.enabled:
                continue
            provider = db.get(LLMProviderConfig, llm_model.provider_config_id)
            if provider is None or not provider.enabled:
                continue
            if str(provider.tenant_id) != payload.tenant_id or str(provider.workspace_id) != payload.workspace_id:
                continue
            allowed = db.scalar(
                select(WorkspaceAllowedModel).where(
                    WorkspaceAllowedModel.workspace_id == UUID(payload.workspace_id),
                    WorkspaceAllowedModel.llm_model_id == llm_model.id,
                )
            )
            if allowed is None:
                continue
            attempts.append((str(provider.id), llm_model.model_name, llm_model.id, "fallback_chain"))
        return attempts

    def _auto_select_model_by_capabilities(
        self,
        db: Session,
        *,
        tenant_id: str,
        workspace_id: str,
        capability_tags: list[str],
        governance: dict[str, Any],
    ) -> tuple[str, str, UUID] | None:
        if not capability_tags:
            return None
        allowed_models = db.scalars(
            select(LLMModel)
            .join(WorkspaceAllowedModel, WorkspaceAllowedModel.llm_model_id == LLMModel.id)
            .join(LLMProviderConfig, LLMProviderConfig.id == LLMModel.provider_config_id)
            .where(
                WorkspaceAllowedModel.workspace_id == UUID(workspace_id),
                LLMModel.enabled.is_(True),
                LLMProviderConfig.enabled.is_(True),
                LLMProviderConfig.tenant_id == UUID(tenant_id),
                LLMProviderConfig.workspace_id == UUID(workspace_id),
            )
        ).all()
        if not allowed_models:
            return None

        enterprise_only = bool(governance.get("enterprise_approved_only_mode", False))
        local_only = bool(governance.get("local_only_mode", False))
        candidates = []
        for model in allowed_models:
            if enterprise_only and not model.enterprise_approved_flag:
                continue
            if local_only and not model.local_private_flag:
                continue
            overlap = len(set(capability_tags).intersection(set(model.capability_tags or [])))
            candidates.append((overlap, model.enterprise_approved_flag, model.local_private_flag, model))
        if not candidates:
            return None
        candidates.sort(key=lambda item: (item[0], item[1], item[2]), reverse=True)
        chosen = candidates[0][3]
        return str(chosen.provider_config_id), chosen.model_name, chosen.id

    def _resolve_intake(self, db: Session, payload: PipelinePlanGenerate) -> PipelineRequirementIntake | None:
        if not payload.requirement_intake_id:
            return None
        intake = db.get(PipelineRequirementIntake, self._parse_uuid(payload.requirement_intake_id, "requirement_intake_id"))
        if intake is None:
            raise ValueError("requirement_intake_not_found")
        if str(intake.tenant_id) != payload.tenant_id or str(intake.workspace_id) != payload.workspace_id:
            raise ValueError("requirement_intake_access_denied")
        return intake

    def _resolve_model_target(
        self,
        db: Session,
        payload: PipelinePlanGenerate,
        *,
        intake: PipelineRequirementIntake | None,
    ) -> tuple[str, str, UUID | None]:
        provider_config_id = payload.provider_config_id
        model_name = payload.model_name
        llm_model_id: UUID | None = None

        if not provider_config_id and intake and intake.selected_provider_config_id:
            provider_config_id = str(intake.selected_provider_config_id)
        if not model_name and intake and intake.selected_llm_model_id:
            llm_model = db.get(LLMModel, intake.selected_llm_model_id)
            if llm_model is not None:
                model_name = llm_model.model_name
                llm_model_id = llm_model.id

        if provider_config_id and not model_name:
            raise ValueError("model_name_required")

        if not provider_config_id:
            setting = db.scalar(
                select(WorkspaceSetting).where(
                    WorkspaceSetting.workspace_id == UUID(payload.workspace_id),
                    WorkspaceSetting.key == self.MODEL_GOVERNANCE_KEY,
                )
            )
            governance = setting.value_json if setting and isinstance(setting.value_json, dict) else {}
            default_model_id = governance.get("default_llm_model_id")
            if not default_model_id:
                raise ValueError("default_model_not_set")
            llm_model = db.get(LLMModel, self._parse_uuid(str(default_model_id), "default_llm_model_id"))
            if llm_model is None:
                raise ValueError("default_llm_model_not_found")
            provider_config_id = str(llm_model.provider_config_id)
            model_name = llm_model.model_name
            llm_model_id = llm_model.id

        if provider_config_id is None or model_name is None:
            raise ValueError("provider_or_model_not_resolved")

        if llm_model_id is None:
            llm_model = db.scalar(
                select(LLMModel).where(
                    LLMModel.provider_config_id == self._parse_uuid(provider_config_id, "provider_config_id"),
                    LLMModel.model_name == model_name,
                )
            )
            if llm_model is not None:
                llm_model_id = llm_model.id

        return provider_config_id, model_name, llm_model_id

    def _collect_source_metadata(
        self,
        db: Session,
        payload: PipelinePlanGenerate,
        *,
        intake: PipelineRequirementIntake | None,
    ) -> dict[str, Any]:
        selected_connection_ids = payload.selected_source_connection_ids
        if not selected_connection_ids and intake:
            selected_connection_ids = intake.selected_source_connection_ids

        selected_tables = payload.selected_tables
        if not selected_tables and intake:
            selected_tables = intake.selected_tables

        connection_uuid_list = [self._parse_uuid(item, "selected_source_connection_ids") for item in selected_connection_ids]
        table_filter_set = {item.lower() for item in selected_tables}

        table_records: list[dict[str, Any]] = []
        relationship_records: list[dict[str, Any]] = []

        if connection_uuid_list:
            connections = db.scalars(
                select(SourceConnection).where(
                    SourceConnection.tenant_id == UUID(payload.tenant_id),
                    SourceConnection.workspace_id == UUID(payload.workspace_id),
                    SourceConnection.id.in_(connection_uuid_list),
                )
            ).all()
        else:
            connections = db.scalars(
                select(SourceConnection).where(
                    SourceConnection.tenant_id == UUID(payload.tenant_id),
                    SourceConnection.workspace_id == UUID(payload.workspace_id),
                )
            ).all()

        selected_connection_uuids = [row.id for row in connections]
        if not selected_connection_uuids:
            return {
                "connections": [],
                "selected_tables": selected_tables,
                "tables": [],
                "relationships": [],
            }

        tables = db.scalars(
            select(SourceTable).where(SourceTable.source_connection_id.in_(selected_connection_uuids))
        ).all()
        schemas = {
            row.id: row
            for row in db.scalars(select(SourceSchema).where(SourceSchema.id.in_([table.source_schema_id for table in tables]))).all()
        }
        columns = db.scalars(
            select(SourceColumn).where(SourceColumn.source_connection_id.in_(selected_connection_uuids))
        ).all()
        columns_by_table: dict[UUID, list[SourceColumn]] = {}
        for column in columns:
            columns_by_table.setdefault(column.source_table_id, []).append(column)

        profiles = {
            row.source_table_id: row
            for row in db.scalars(select(SourceProfile).where(SourceProfile.source_connection_id.in_(selected_connection_uuids))).all()
        }

        table_id_by_path: dict[tuple[str, str], UUID] = {}
        for table in tables:
            schema = schemas.get(table.source_schema_id)
            if schema is None:
                continue
            path = f"{schema.name}.{table.name}".lower()
            table_id_by_path[(schema.name, table.name)] = table.id
            if table_filter_set and path not in table_filter_set and table.name.lower() not in table_filter_set:
                continue

            table_records.append(
                {
                    "schema": schema.name,
                    "table": table.name,
                    "row_count": table.row_count,
                    "columns": [
                        {
                            "name": item.name,
                            "data_type": item.data_type,
                            "is_nullable": item.is_nullable,
                        }
                        for item in sorted(
                            columns_by_table.get(table.id, []),
                            key=lambda col: col.ordinal_position or 9999,
                        )
                    ],
                    "profile": profiles.get(table.id).profile_json if table.id in profiles else {},
                    "candidate_primary_keys": (
                        table.metadata_json.get("candidate_primary_keys", [])
                        if isinstance(table.metadata_json, dict)
                        else []
                    ),
                }
            )

        selected_table_ids = {
            table_id_by_path[(item["schema"], item["table"])]
            for item in table_records
            if (item["schema"], item["table"]) in table_id_by_path
        }
        relationships = db.scalars(
            select(TableRelationship).where(TableRelationship.source_connection_id.in_(selected_connection_uuids))
        ).all()

        table_name_by_id = {}
        for table in tables:
            schema = schemas.get(table.source_schema_id)
            if schema is None:
                continue
            table_name_by_id[table.id] = f"{schema.name}.{table.name}"

        for relationship in relationships:
            if selected_table_ids and (
                relationship.from_source_table_id not in selected_table_ids
                and relationship.to_source_table_id not in selected_table_ids
            ):
                continue
            relationship_records.append(
                {
                    "from_table": table_name_by_id.get(relationship.from_source_table_id),
                    "from_column": relationship.from_column_name,
                    "to_table": table_name_by_id.get(relationship.to_source_table_id),
                    "to_column": relationship.to_column_name,
                    "relationship_type": relationship.relationship_type,
                    "confidence_score": relationship.confidence_score,
                    "review_status": relationship.review_status,
                    "rationale": relationship.rationale,
                }
            )

        return {
            "connections": [str(item.id) for item in connections],
            "selected_tables": selected_tables,
            "tables": table_records,
            "relationships": relationship_records,
        }

    @staticmethod
    def _build_prompt(
        *,
        payload: PipelinePlanGenerate,
        intake: PipelineRequirementIntake | None,
        source_metadata: dict[str, Any],
    ) -> str:
        intake_context = {}
        if intake is not None:
            intake_context = {
                "project_name": intake.project_name,
                "business_goal": intake.business_goal,
                "target_platform": intake.target_platform,
                "design_pattern": intake.design_pattern,
            }

        return (
            "You are a senior analytics engineering architect. "
            "Generate a practical and implementation-ready pipeline planning response in strict JSON.\n\n"
            f"Natural language requirement:\n{payload.requirement_text}\n\n"
            f"Requirement intake context:\n{json.dumps(intake_context, indent=2)}\n\n"
            f"Selected source metadata snapshot:\n{json.dumps(source_metadata, indent=2)}\n\n"
            "Output quality rules:\n"
            "- Be specific and execution-oriented.\n"
            "- Keep assumptions explicit and testable.\n"
            "- Use layer design entries for raw, staging, intermediate, marts.\n"
            "- Include concrete data quality rules.\n"
            "- Candidate fact/dimension tables should map to provided source metadata.\n"
        )

    @staticmethod
    def _parse_uuid(raw: str, field: str) -> UUID:
        try:
            return UUID(raw)
        except ValueError as exc:
            raise ValueError(f"invalid_uuid:{field}") from exc


pipeline_planning_service = PipelinePlanningService()
