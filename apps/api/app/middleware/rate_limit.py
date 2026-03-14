from __future__ import annotations

from collections import defaultdict, deque
from threading import Lock
from time import time

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse


class RateLimitMiddleware(BaseHTTPMiddleware):
    def __init__(  # noqa: PLR0913
        self,
        app,  # noqa: ANN001
        *,
        enabled: bool,
        requests_per_window: int,
        window_seconds: int,
        exempt_path_prefixes: list[str] | None = None,
        trust_proxy_headers: bool = False,
    ) -> None:
        super().__init__(app)
        self.enabled = enabled
        self.requests_per_window = max(1, requests_per_window)
        self.window_seconds = max(1, window_seconds)
        self.exempt_path_prefixes = exempt_path_prefixes or []
        self.trust_proxy_headers = trust_proxy_headers
        self._buckets: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def _is_exempt(self, path: str) -> bool:
        return any(path.startswith(prefix) for prefix in self.exempt_path_prefixes)

    def _client_id(self, request: Request) -> str:
        if self.trust_proxy_headers:
            forwarded = request.headers.get("x-forwarded-for")
            if forwarded:
                # First value is original client IP in common proxy setups.
                return forwarded.split(",")[0].strip()
        if request.client and request.client.host:
            return request.client.host
        return "unknown"

    async def dispatch(self, request: Request, call_next):  # noqa: ANN001
        if not self.enabled or self._is_exempt(request.url.path):
            return await call_next(request)

        now = time()
        key = f"{self._client_id(request)}:{request.url.path}"
        with self._lock:
            bucket = self._buckets[key]
            cutoff = now - self.window_seconds
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= self.requests_per_window:
                retry_after = max(1, int(self.window_seconds - (now - bucket[0])))
                return JSONResponse(
                    status_code=429,
                    content={
                        "error": {
                            "code": "rate_limit_exceeded",
                            "message": "Too many requests",
                            "details": {"retry_after_seconds": retry_after},
                        },
                        "detail": "rate_limit_exceeded",
                    },
                    headers={"Retry-After": str(retry_after)},
                )
            bucket.append(now)

        return await call_next(request)
