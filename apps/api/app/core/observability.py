from __future__ import annotations

import logging
import time
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar, Token
from dataclasses import dataclass

request_id_ctx_var: ContextVar[str] = ContextVar("request_id", default="-")
trace_id_ctx_var: ContextVar[str] = ContextVar("trace_id", default="-")
correlation_id_ctx_var: ContextVar[str] = ContextVar("correlation_id", default="-")


@dataclass(frozen=True)
class ContextTokens:
    request_id: Token[str]
    trace_id: Token[str]
    correlation_id: Token[str]


def set_context(*, request_id: str, trace_id: str, correlation_id: str) -> ContextTokens:
    return ContextTokens(
        request_id=request_id_ctx_var.set(request_id),
        trace_id=trace_id_ctx_var.set(trace_id),
        correlation_id=correlation_id_ctx_var.set(correlation_id),
    )


def reset_context(tokens: ContextTokens) -> None:
    request_id_ctx_var.reset(tokens.request_id)
    trace_id_ctx_var.reset(tokens.trace_id)
    correlation_id_ctx_var.reset(tokens.correlation_id)


def get_context() -> dict[str, str]:
    return {
        "request_id": request_id_ctx_var.get(),
        "trace_id": trace_id_ctx_var.get(),
        "correlation_id": correlation_id_ctx_var.get(),
    }


def extract_trace_id(traceparent: str | None) -> str | None:
    if not traceparent:
        return None
    # W3C traceparent: version-traceid-parentid-flags
    parts = traceparent.split("-")
    if len(parts) != 4:
        return None
    candidate = parts[1].strip().lower()
    if len(candidate) != 32:
        return None
    if any(ch not in "0123456789abcdef" for ch in candidate):
        return None
    return candidate


def log_event(logger: logging.Logger, event: str, **fields) -> None:  # noqa: ANN003
    logger.info(event, extra={"event": event, "data": fields})


@contextmanager
def service_boundary(
    logger: logging.Logger,
    *,
    service: str,
    operation: str,
    **labels,
) -> Iterator[None]:
    start = time.perf_counter()
    span_cm = None
    span = None
    try:
        from opentelemetry import trace

        tracer = trace.get_tracer("aidpg.api")
        span_cm = tracer.start_as_current_span(f"{service}.{operation}")
        span = span_cm.__enter__()
        for key, value in labels.items():
            span.set_attribute(f"aidpg.{key}", str(value))
    except Exception:  # noqa: BLE001
        span_cm = None
        span = None

    log_event(logger, "service_boundary.start", service=service, operation=operation, **labels)
    try:
        yield
        elapsed_ms = int((time.perf_counter() - start) * 1000)
        if span is not None:
            span.set_attribute("aidpg.duration_ms", elapsed_ms)
        log_event(
            logger,
            "service_boundary.finish",
            service=service,
            operation=operation,
            duration_ms=elapsed_ms,
            outcome="success",
            **labels,
        )
    except Exception as exc:  # noqa: BLE001
        elapsed_ms = int((time.perf_counter() - start) * 1000)
        if span is not None:
            span.set_attribute("aidpg.duration_ms", elapsed_ms)
            span.set_attribute("aidpg.error", str(exc))
        log_event(
            logger,
            "service_boundary.finish",
            service=service,
            operation=operation,
            duration_ms=elapsed_ms,
            outcome="error",
            error=str(exc),
            **labels,
        )
        raise
    finally:
        if span_cm is not None:
            span_cm.__exit__(None, None, None)
