from fastapi import APIRouter

from app.api.v1.endpoints.admin import router as admin_router
from app.api.v1.endpoints.agentic import router as agentic_router
from app.api.v1.endpoints.auth import router as auth_router
from app.api.v1.endpoints.health import router as health_router
from app.api.v1.endpoints.llm import router as llm_router
from app.api.v1.endpoints.model_governance import router as model_governance_router
from app.api.v1.endpoints.pipelines import router as pipeline_generator_router
from app.api.v1.endpoints.providers import router as openai_providers_router
from app.api.v1.endpoints.providers_ollama import router as ollama_providers_router
from app.api.v1.endpoints.sources import router as sources_router
from app.api.v1.endpoints.workspaces import router as workspaces_router

api_router = APIRouter()
api_router.include_router(health_router)
api_router.include_router(auth_router)
api_router.include_router(workspaces_router)
api_router.include_router(admin_router)
api_router.include_router(agentic_router)
api_router.include_router(model_governance_router)
api_router.include_router(pipeline_generator_router)
api_router.include_router(llm_router)
api_router.include_router(openai_providers_router)
api_router.include_router(ollama_providers_router)
api_router.include_router(sources_router)
