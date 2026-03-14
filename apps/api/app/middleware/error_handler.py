import logging

from fastapi import status
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

from app.core.exceptions import AppException

logger = logging.getLogger(__name__)


class ErrorHandlingMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        try:
            return await call_next(request)
        except AppException as exc:
            return JSONResponse(
                status_code=exc.status_code,
                content={
                    "error": {
                        "code": exc.code,
                        "message": exc.message,
                        "details": exc.details,
                        "request_id": getattr(request.state, "request_id", None),
                        "trace_id": getattr(request.state, "trace_id", None),
                    },
                    "detail": exc.code,
                },
            )
        except Exception as exc:  # noqa: BLE001
            logger.exception("Unhandled exception", exc_info=exc)
            return JSONResponse(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                content={
                    "error": {
                        "code": "internal_server_error",
                        "message": "An unexpected error occurred.",
                        "request_id": getattr(request.state, "request_id", None),
                        "trace_id": getattr(request.state, "trace_id", None),
                    },
                    "detail": "internal_server_error",
                },
            )
