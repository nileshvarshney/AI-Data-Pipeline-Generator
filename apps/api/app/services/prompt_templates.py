from __future__ import annotations

import string
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import PipelineRequirementIntake, PromptExecution, PromptTemplate


class SafeVariableMap(dict[str, Any]):
    def __missing__(self, key: str) -> str:
        return "{" + key + "}"


@dataclass(slots=True)
class PromptTemplateCreate:
    tenant_id: str
    workspace_id: str
    name: str
    template_kind: str
    template_text: str
    variables_schema: dict[str, str] = field(default_factory=dict)
    changelog: str | None = None
    capability_tags: list[str] = field(default_factory=list)
    enterprise_approved_flag: bool = False
    is_active: bool = True
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class RequirementIntakeCreate:
    tenant_id: str
    workspace_id: str
    actor_user_id: str | None
    project_name: str
    business_goal: str
    selected_source_connection_ids: list[str]
    selected_tables: list[str]
    target_platform: str
    design_pattern: str
    selected_provider_config_id: str | None
    selected_llm_model_id: str | None
    compare_llm_model_ids: list[str]
    metadata: dict[str, Any] = field(default_factory=dict)


class PromptTemplateService:
    DEFAULT_TEMPLATE_NAME = "pipeline.requirement_intake"

    def list_templates(
        self,
        db: Session,
        *,
        tenant_id: str,
        workspace_id: str,
        name: str | None = None,
    ) -> list[PromptTemplate]:
        stmt = select(PromptTemplate).where(
            PromptTemplate.tenant_id == UUID(tenant_id),
            PromptTemplate.workspace_id == UUID(workspace_id),
        )
        if name:
            stmt = stmt.where(PromptTemplate.name == name)

        return db.scalars(stmt.order_by(PromptTemplate.name.asc(), PromptTemplate.version.desc())).all()

    def create_template_version(self, db: Session, payload: PromptTemplateCreate) -> PromptTemplate:
        next_version = self._next_version(
            db,
            tenant_id=payload.tenant_id,
            workspace_id=payload.workspace_id,
            name=payload.name,
        )

        if payload.is_active:
            db.query(PromptTemplate).filter(
                PromptTemplate.tenant_id == UUID(payload.tenant_id),
                PromptTemplate.workspace_id == UUID(payload.workspace_id),
                PromptTemplate.name == payload.name,
            ).update({PromptTemplate.is_active: False}, synchronize_session=False)

        entity = PromptTemplate(
            tenant_id=UUID(payload.tenant_id),
            workspace_id=UUID(payload.workspace_id),
            name=payload.name,
            template_kind=payload.template_kind,
            template_text=payload.template_text,
            version=next_version,
            variables_schema_json=payload.variables_schema,
            changelog=payload.changelog,
            capability_tags=payload.capability_tags,
            enterprise_approved_flag=payload.enterprise_approved_flag,
            is_active=payload.is_active,
            metadata_json=payload.metadata,
        )
        db.add(entity)
        db.flush()
        return entity

    def ensure_default_template(self, db: Session, *, tenant_id: str, workspace_id: str) -> PromptTemplate:
        existing = self.resolve_template(
            db,
            tenant_id=tenant_id,
            workspace_id=workspace_id,
            name=self.DEFAULT_TEMPLATE_NAME,
            version=None,
        )
        if existing is not None:
            return existing

        default_payload = PromptTemplateCreate(
            tenant_id=tenant_id,
            workspace_id=workspace_id,
            name=self.DEFAULT_TEMPLATE_NAME,
            template_kind="pipeline_planning",
            template_text=(
                "You are a senior data platform architect.\n"
                "Project: {project_name}\n"
                "Business Goal: {business_goal}\n"
                "Selected Source Connections: {selected_source_connection_ids}\n"
                "Selected Tables: {selected_tables}\n"
                "Target Platform: {target_platform}\n"
                "Design Pattern: {design_pattern}\n"
                "Primary Provider Config ID: {selected_provider_config_id}\n"
                "Primary Model ID: {selected_llm_model_id}\n"
                "Compare Models: {compare_llm_model_ids}\n"
                "Return a practical pipeline implementation plan with phased tasks, risks, and validation checklist."
            ),
            variables_schema={
                "project_name": "string",
                "business_goal": "string",
                "selected_source_connection_ids": "array[string]",
                "selected_tables": "array[string]",
                "target_platform": "string",
                "design_pattern": "string",
                "selected_provider_config_id": "string|null",
                "selected_llm_model_id": "string|null",
                "compare_llm_model_ids": "array[string]",
            },
            changelog="Initial default template",
            capability_tags=["planning", "pipeline"],
            enterprise_approved_flag=True,
            is_active=True,
        )
        return self.create_template_version(db, default_payload)

    def resolve_template(
        self,
        db: Session,
        *,
        tenant_id: str,
        workspace_id: str,
        name: str,
        version: int | None,
    ) -> PromptTemplate | None:
        stmt = select(PromptTemplate).where(
            PromptTemplate.tenant_id == UUID(tenant_id),
            PromptTemplate.workspace_id == UUID(workspace_id),
            PromptTemplate.name == name,
        )
        if version is not None:
            stmt = stmt.where(PromptTemplate.version == version)
            return db.scalar(stmt)
        return db.scalar(stmt.where(PromptTemplate.is_active.is_(True)).order_by(PromptTemplate.version.desc()))

    def render_template(
        self,
        template: PromptTemplate,
        variables: Mapping[str, Any],
    ) -> tuple[str, dict[str, Any]]:
        formatter = string.Formatter()
        expected = sorted(
            {
                field_name
                for _, field_name, _, _ in formatter.parse(template.template_text)
                if field_name
            }
        )
        rendered = template.template_text.format_map(SafeVariableMap(**dict(variables)))
        missing = sorted([name for name in expected if name not in variables])
        metadata = {
            "template_name": template.name,
            "template_kind": template.template_kind,
            "template_version": template.version,
            "expected_variables": expected,
            "provided_variables": sorted(list(variables.keys())),
            "missing_variables": missing,
            "rendered_length": len(rendered),
        }
        return rendered, metadata

    def create_requirement_intake(self, db: Session, payload: RequirementIntakeCreate) -> PipelineRequirementIntake:
        entity = PipelineRequirementIntake(
            tenant_id=UUID(payload.tenant_id),
            workspace_id=UUID(payload.workspace_id),
            actor_user_id=UUID(payload.actor_user_id) if payload.actor_user_id else None,
            project_name=payload.project_name,
            business_goal=payload.business_goal,
            selected_source_connection_ids=payload.selected_source_connection_ids,
            selected_tables=payload.selected_tables,
            target_platform=payload.target_platform,
            design_pattern=payload.design_pattern,
            selected_provider_config_id=UUID(payload.selected_provider_config_id)
            if payload.selected_provider_config_id
            else None,
            selected_llm_model_id=UUID(payload.selected_llm_model_id)
            if payload.selected_llm_model_id
            else None,
            compare_llm_model_ids=payload.compare_llm_model_ids,
            status="submitted",
            metadata_json=payload.metadata,
        )
        db.add(entity)
        db.flush()
        return entity

    def log_rendered_prompt(
        self,
        db: Session,
        *,
        tenant_id: str,
        workspace_id: str,
        actor_user_id: str | None,
        intake_id: str,
        template: PromptTemplate,
        rendered_prompt: str,
        prompt_variables: dict[str, Any],
        rendered_prompt_metadata: dict[str, Any],
        metadata: dict[str, Any],
    ) -> PromptExecution:
        execution = PromptExecution(
            tenant_id=UUID(tenant_id),
            workspace_id=UUID(workspace_id),
            actor_user_id=UUID(actor_user_id) if actor_user_id else None,
            prompt_template_id=template.id,
            prompt_template_version=template.version,
            status="rendered_only",
            input_prompt=rendered_prompt,
            output_text=None,
            prompt_variables_json=prompt_variables,
            rendered_prompt_metadata_json=rendered_prompt_metadata,
            metadata_json={
                **metadata,
                "source": "requirement_intake",
                "pipeline_requirement_intake_id": intake_id,
            },
        )
        db.add(execution)
        db.flush()
        return execution

    @staticmethod
    def _next_version(db: Session, *, tenant_id: str, workspace_id: str, name: str) -> int:
        current_max = db.scalar(
            select(func.max(PromptTemplate.version)).where(
                PromptTemplate.tenant_id == UUID(tenant_id),
                PromptTemplate.workspace_id == UUID(workspace_id),
                PromptTemplate.name == name,
            )
        )
        return int(current_max or 0) + 1


prompt_template_service = PromptTemplateService()
