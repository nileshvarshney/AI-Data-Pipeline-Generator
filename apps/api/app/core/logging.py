import logging
from logging.config import dictConfig

from app.core.observability import correlation_id_ctx_var, request_id_ctx_var, trace_id_ctx_var
from app.core.config import Settings


class RequestIdFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id_ctx_var.get()
        record.trace_id = trace_id_ctx_var.get()
        record.correlation_id = correlation_id_ctx_var.get()
        return True


def configure_logging(settings: Settings) -> None:
    formatter = "json" if settings.app_log_json else "plain"

    dictConfig(
        {
            "version": 1,
            "disable_existing_loggers": False,
            "filters": {
                "request_id": {
                    "()": "app.core.logging.RequestIdFilter",
                }
            },
            "formatters": {
                "plain": {
                    "format": (
                        "%(asctime)s %(levelname)s [%(name)s] "
                        "[request_id=%(request_id)s trace_id=%(trace_id)s correlation_id=%(correlation_id)s] "
                        "%(message)s"
                    ),
                },
                "json": {
                    "()": "pythonjsonlogger.jsonlogger.JsonFormatter",
                    "fmt": (
                        "%(asctime)s %(levelname)s %(name)s %(message)s "
                        "%(request_id)s %(trace_id)s %(correlation_id)s %(event)s %(data)s"
                    ),
                },
            },
            "handlers": {
                "default": {
                    "class": "logging.StreamHandler",
                    "formatter": formatter,
                    "filters": ["request_id"],
                }
            },
            "root": {
                "handlers": ["default"],
                "level": settings.app_log_level,
            },
        }
    )
