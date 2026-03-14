from uuid import uuid4

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from app.core.observability import extract_trace_id, reset_context, set_context


class RequestIdMiddleware(BaseHTTPMiddleware):
    request_id_header = "X-Request-ID"
    trace_id_header = "X-Trace-ID"
    correlation_id_header = "X-Correlation-ID"

    async def dispatch(self, request: Request, call_next):
        request_id = request.headers.get(self.request_id_header, str(uuid4()))
        trace_id = request.headers.get(self.trace_id_header)
        if not trace_id:
            trace_id = extract_trace_id(request.headers.get("traceparent")) or request_id.replace("-", "")[:32]
        correlation_id = request.headers.get(self.correlation_id_header, request_id)

        request.state.request_id = request_id
        request.state.trace_id = trace_id
        request.state.correlation_id = correlation_id

        tokens = set_context(
            request_id=request_id,
            trace_id=trace_id,
            correlation_id=correlation_id,
        )
        try:
            response: Response = await call_next(request)
        finally:
            reset_context(tokens)

        response.headers[self.request_id_header] = request_id
        response.headers[self.trace_id_header] = trace_id
        response.headers[self.correlation_id_header] = correlation_id
        return response
