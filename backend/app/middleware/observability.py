import re
import time
import uuid

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware

from app.utils.logging import get_logger

logger = get_logger("documind.http")
_VALID_REQUEST_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")


def resolve_safe_request_id(raw_header: str | None) -> str:
    """Validate incoming X-Request-ID against strict allowlist; generate UUID otherwise."""
    if raw_header and _VALID_REQUEST_ID_RE.match(raw_header):
        return raw_header
    return str(uuid.uuid4())


class RequestObservabilityMiddleware(BaseHTTPMiddleware):
    """Attach validated X-Request-ID correlation headers and log request latency safely."""

    async def dispatch(self, request: Request, call_next):
        req_id = resolve_safe_request_id(request.headers.get("X-Request-ID"))
        start = time.perf_counter()
        response = await call_next(request)
        duration_ms = round((time.perf_counter() - start) * 1000.0, 2)

        response.headers["X-Request-ID"] = req_id
        if request.url.path not in {"/health", "/ready", "/health/worker"}:
            logger.info(
                "request_id=%s method=%s path=%s status=%d duration_ms=%.2f",
                req_id,
                request.method,
                request.url.path,
                response.status_code,
                duration_ms,
            )
        return response
