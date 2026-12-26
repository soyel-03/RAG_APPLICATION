import time
import uuid

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware

from app.utils.logging import get_logger

logger = get_logger("documind.http")


class RequestObservabilityMiddleware(BaseHTTPMiddleware):
    """Attach X-Request-ID correlation headers and log request latency safely."""

    async def dispatch(self, request: Request, call_next):
        req_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        start = time.perf_counter()
        response = await call_next(request)
        duration_ms = round((time.perf_counter() - start) * 1000.0, 2)

        response.headers["X-Request-ID"] = req_id
        if request.url.path not in {"/health", "/ready"}:
            logger.info(
                "request_id=%s method=%s path=%s status=%d duration_ms=%.2f",
                req_id,
                request.method,
                request.url.path,
                response.status_code,
                duration_ms,
            )
        return response
