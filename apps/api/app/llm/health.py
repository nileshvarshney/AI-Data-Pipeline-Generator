from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import LLMProviderConfig
from app.llm.registry import ProviderRegistry


@dataclass(slots=True)
class ProviderConfigHealth:
    provider_config_id: str
    provider_name: str
    status: str
    detail: str | None


class ProviderHealthService:
    def __init__(self, registry: ProviderRegistry) -> None:
        self.registry = registry

    def check_enabled_provider_configs(self, db: Session) -> list[ProviderConfigHealth]:
        configs = db.scalars(
            select(LLMProviderConfig).where(LLMProviderConfig.enabled.is_(True))
        ).all()

        results: list[ProviderConfigHealth] = []
        for config in configs:
            provider = self.registry.get(config.provider_name)
            if provider is None:
                results.append(
                    ProviderConfigHealth(
                        provider_config_id=str(config.id),
                        provider_name=config.provider_name,
                        status="unregistered",
                        detail="No provider adapter registered.",
                    )
                )
                continue

            health = provider.health_check(
                config={
                    "base_url": config.base_url,
                    "timeout_seconds": config.timeout_seconds,
                    "retry_count": config.retry_count,
                    "metadata": config.metadata_json or {},
                }
            )
            results.append(
                ProviderConfigHealth(
                    provider_config_id=str(config.id),
                    provider_name=config.provider_name,
                    status=health.status,
                    detail=health.detail,
                )
            )

        return results
