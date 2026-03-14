from __future__ import annotations

from dataclasses import dataclass

from app.agentic.backends import (
    NoOpMetadataRagEngine,
    NoOpRepairRecommender,
    NoOpRootCauseAnalyzer,
    NoOpSchemaDriftDetector,
)
from app.agentic.contracts import (
    MetadataRagEngine,
    RepairRecommender,
    RootCauseAnalyzer,
    SchemaDriftDetector,
)


@dataclass(slots=True)
class AgenticExtensionRegistry:
    schema_drift_detector: SchemaDriftDetector
    root_cause_analyzer: RootCauseAnalyzer
    repair_recommender: RepairRecommender
    metadata_rag_engine: MetadataRagEngine

    def capabilities(self) -> dict[str, str]:
        return {
            "schema_drift_detector": self.schema_drift_detector.__class__.__name__,
            "root_cause_analyzer": self.root_cause_analyzer.__class__.__name__,
            "repair_recommender": self.repair_recommender.__class__.__name__,
            "metadata_rag_engine": self.metadata_rag_engine.__class__.__name__,
        }


_registry: AgenticExtensionRegistry | None = None


def setup_agentic_extension_registry(
    *,
    schema_drift_detector: SchemaDriftDetector | None = None,
    root_cause_analyzer: RootCauseAnalyzer | None = None,
    repair_recommender: RepairRecommender | None = None,
    metadata_rag_engine: MetadataRagEngine | None = None,
) -> None:
    global _registry
    _registry = AgenticExtensionRegistry(
        schema_drift_detector=schema_drift_detector or NoOpSchemaDriftDetector(),
        root_cause_analyzer=root_cause_analyzer or NoOpRootCauseAnalyzer(),
        repair_recommender=repair_recommender or NoOpRepairRecommender(),
        metadata_rag_engine=metadata_rag_engine or NoOpMetadataRagEngine(),
    )


def get_agentic_extension_registry() -> AgenticExtensionRegistry:
    global _registry
    if _registry is None:
        setup_agentic_extension_registry()
    assert _registry is not None
    return _registry
