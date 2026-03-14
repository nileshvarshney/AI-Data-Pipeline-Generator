from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.agentic import setup_agentic_extension_registry
from app.api import api_router
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.db.session import get_session_maker
from app.llm import setup_provider_registry
from app.middleware import ErrorHandlingMiddleware, RateLimitMiddleware, RequestIdMiddleware, SecurityHeadersMiddleware
from app.sources import setup_source_connector_registry
from app.services.demo_seed import seed_demo_data
from app.services.rbac import ensure_default_rbac_seed

settings = get_settings()
configure_logging(settings)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI):
    setup_agentic_extension_registry()
    setup_provider_registry()
    setup_source_connector_registry()
    db = get_session_maker()()
    try:
        try:
            ensure_default_rbac_seed(db)
            seed_demo_data(db, settings)
            db.commit()
        except Exception as exc:  # noqa: BLE001
            db.rollback()
            logger.info("Startup seeding skipped: %s", exc)
    finally:
        db.close()
    yield


app = FastAPI(
    title=settings.app_name,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(
    RateLimitMiddleware,
    enabled=settings.rate_limit_enabled,
    requests_per_window=settings.rate_limit_requests,
    window_seconds=settings.rate_limit_window_seconds,
    exempt_path_prefixes=settings.rate_limit_exempt_paths,
    trust_proxy_headers=settings.app_trust_proxy_headers,
)
app.add_middleware(
    SecurityHeadersMiddleware,
    enable_hsts=settings.secure_headers_hsts_enabled and settings.app_env != "development",
)
app.add_middleware(RequestIdMiddleware)
app.add_middleware(ErrorHandlingMiddleware)
app.include_router(api_router)


def _normalized_error(
    request: Request,
    *,
    status_code: int,
    code: str,
    message: str,
    details=None,  # noqa: ANN001
    legacy_detail=None,  # noqa: ANN001
) -> JSONResponse:
    payload = {
        "error": {
            "code": code,
            "message": message,
            "details": details,
            "request_id": getattr(request.state, "request_id", None),
            "trace_id": getattr(request.state, "trace_id", None),
        },
        "detail": legacy_detail if legacy_detail is not None else code,
    }
    return JSONResponse(status_code=status_code, content=payload)


@app.exception_handler(HTTPException)
async def normalized_http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
    detail = exc.detail
    if isinstance(detail, str):
        code = detail
        message = detail.replace("_", " ")
    else:
        code = "http_error"
        message = "Request failed"
    return _normalized_error(
        request,
        status_code=exc.status_code,
        code=code,
        message=message,
        details=detail if not isinstance(detail, str) else None,
        legacy_detail=detail,
    )


@app.exception_handler(RequestValidationError)
async def normalized_validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    return _normalized_error(
        request,
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        code="validation_error",
        message="Request validation failed",
        details=exc.errors(),
        legacy_detail=exc.errors(),
    )


@app.get("/")
def root() -> dict[str, str]:
    return {"name": settings.app_name, "version": "v1", "docs": "/docs"}
