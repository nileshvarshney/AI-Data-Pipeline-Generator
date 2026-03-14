from fastapi import APIRouter, status

from app.core.exceptions import AppException
from app.db.session import check_db_connection

router = APIRouter(prefix="/health", tags=["health"])


@router.get("", status_code=status.HTTP_200_OK)
def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/live", status_code=status.HTTP_200_OK)
def liveness() -> dict[str, str]:
    return {"status": "alive"}


@router.get("/ready", status_code=status.HTTP_200_OK)
def readiness() -> dict[str, str]:
    try:
        check_db_connection()
    except Exception as exc:  # noqa: BLE001
        raise AppException(
            code="service_not_ready",
            message="Database connectivity check failed.",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            details={"cause": str(exc)},
        ) from exc
    return {"status": "ready"}
