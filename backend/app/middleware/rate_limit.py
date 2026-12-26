import time
from collections import defaultdict, deque
from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from app.config import get_settings


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Sliding-window rate limiter per client IP with stricter limits on auth routes."""

    def __init__(self, app):
        super().__init__(app)
        self.requests: dict[str, deque[float]] = defaultdict(deque)
        self.auth_requests: dict[str, deque[float]] = defaultdict(deque)

    async def dispatch(self, request: Request, call_next):
        path = request.url.path
        if path in {"/health", "/ready", "/health/worker"}:
            return await call_next(request)

        settings = get_settings()
        client_ip = request.client.host if request.client else "unknown"
        now = time.time()
        window_start = now - 60.0

        # Stricter brute-force protection on login & registration
        if path in {"/api/auth/login", "/api/auth/register"}:
            aq = self.auth_requests[client_ip]
            while aq and aq[0] < window_start:
                aq.popleft()
            if len(aq) >= 20:
                return JSONResponse(
                    status_code=429,
                    content={"detail": "Too many authentication attempts. Please wait a minute and try again."},
                )
            aq.append(now)

        limit = settings.RATE_LIMIT_REQUESTS_PER_MINUTE
        q = self.requests[client_ip]
        while q and q[0] < window_start:
            q.popleft()

        if len(q) >= limit:
            return JSONResponse(
                status_code=429,
                content={"detail": "Rate limit exceeded. Please wait a moment and try again."},
            )

        q.append(now)
        return await call_next(request)
