from app.api.v1.endpoints.admin import router as admin_router
from app.api.v1.endpoints.auth import router as auth_router
from app.api.v1.endpoints.health import router as health_router
from app.api.v1.endpoints.llm import router as llm_router
from app.api.v1.endpoints.model_governance import router as model_governance_router
from app.api.v1.endpoints.pipelines import router as pipeline_generator_router
from app.api.v1.endpoints.providers import router as openai_providers_router
from app.api.v1.endpoints.providers_ollama import router as ollama_providers_router
from app.api.v1.endpoints.sources import router as sources_router
from app.api.v1.endpoints.workspaces import router as workspaces_router

__all__ = [
    "health_router",
    "auth_router",
    "workspaces_router",
    "admin_router",
    "model_governance_router",
    "pipeline_generator_router",
    "llm_router",
    "openai_providers_router",
    "ollama_providers_router",
    "sources_router",
]
