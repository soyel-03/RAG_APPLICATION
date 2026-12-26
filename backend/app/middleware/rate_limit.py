from collections import OrderedDict, deque
import ipaddress
import threading
import time
from typing import Optional

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from app.config import get_settings
from app.utils.logging import get_logger

logger = get_logger(__name__)

_REDIS_LUA_INCR_EXPIRE = """
local current = redis.call('INCR', KEYS[1])
if current == 1 then
    redis.call('EXPIRE', KEYS[1], tonumber(ARGV[1]))
end
return current
"""


def extract_client_ip(request: Request, trusted_proxies: set[str]) -> str:
    """
    Extract client IP safely. Only honors X-Forwarded-For when the immediate
    peer IP is explicitly listed in TRUSTED_PROXIES (or '*').
    """
    peer_ip = request.client.host if request.client else "unknown"
    if not trusted_proxies:
        return peer_ip

    is_trusted = "*" in trusted_proxies or peer_ip in trusted_proxies
    if not is_trusted:
        try:
            peer_addr = ipaddress.ip_address(peer_ip)
            for entry in trusted_proxies:
                if "/" in entry and peer_addr in ipaddress.ip_network(entry, strict=False):
                    is_trusted = True
                    break
        except ValueError:
            is_trusted = False

    if is_trusted:
        xff = request.headers.get("X-Forwarded-For", "")
        if xff:
            first_ip = xff.split(",")[0].strip()
            if first_ip:
                return first_ip
    return peer_ip


class SharedRateLimiter:
    """
    Atomic Redis-backed rate limiter with TTL expiration and a bounded
    in-memory fallback for single-instance local development.
    """

    def __init__(self, redis_client=None, max_local_keys: int = 4096):
        self._redis = redis_client
        self._redis_checked = redis_client is not None
        self._local_lock = threading.Lock()
        self._local_buckets: OrderedDict[str, deque[float]] = OrderedDict()
        self._max_local_keys = max_local_keys

    def _get_redis(self):
        if self._redis_checked:
            return self._redis
        settings = get_settings()
        self._redis_checked = True
        if not settings.REDIS_URL:
            return None
        try:
            import redis

            self._redis = redis.Redis.from_url(
                settings.REDIS_URL,
                socket_connect_timeout=1.5,
                socket_timeout=1.5,
                decode_responses=True,
            )
        except Exception as exc:
            logger.warning("Redis client initialization failed: %s", exc)
            self._redis = None
        return self._redis

    def check_limit(
        self,
        bucket_key: str,
        limit: int,
        window_seconds: int = 60,
        fail_closed: bool = False,
    ) -> tuple[bool, bool]:
        """
        Returns (allowed, backend_unavailable).
        Uses atomic Redis INCR+EXPIRE when REDIS_URL is configured.
        """
        client = self._get_redis()
        if client is not None:
            try:
                count = int(client.eval(_REDIS_LUA_INCR_EXPIRE, 1, bucket_key, window_seconds))
                return (count <= limit), False
            except Exception as exc:
                logger.warning("Redis rate-limit check failed: %s", exc)
                if fail_closed:
                    return False, True

        # Bounded in-memory fallback (single-instance dev/fallback only)
        now = time.time()
        window_start = now - float(window_seconds)
        with self._local_lock:
            q = self._local_buckets.get(bucket_key)
            if q is None:
                if len(self._local_buckets) >= self._max_local_keys:
                    self._local_buckets.popitem(last=False)
                q = deque()
                self._local_buckets[bucket_key] = q
            else:
                self._local_buckets.move_to_end(bucket_key)

            while q and q[0] < window_start:
                q.popleft()
            if len(q) >= limit:
                return False, False
            q.append(now)
            return True, False


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Enforces shared or bounded-local rate limits with stricter auth protection."""

    def __init__(self, app, limiter: Optional[SharedRateLimiter] = None):
        super().__init__(app)
        self.limiter = limiter or SharedRateLimiter()

    async def dispatch(self, request: Request, call_next):
        path = request.url.path
        if path in {"/health", "/ready", "/health/worker"}:
            return await call_next(request)

        settings = get_settings()
        client_ip = extract_client_ip(request, settings.trusted_proxies_set)
        window_bucket = int(time.time() // 60)

        if path in {"/api/auth/login", "/api/auth/register"}:
            allowed, unavailable = self.limiter.check_limit(
                bucket_key=f"rl:auth:{client_ip}:{window_bucket}",
                limit=settings.AUTH_RATE_LIMIT_PER_MINUTE,
                window_seconds=60,
                fail_closed=settings.RATE_LIMIT_FAIL_CLOSED_AUTH,
            )
            if unavailable:
                return JSONResponse(
                    status_code=503,
                    content={"detail": "Authentication rate-limit backend unavailable. Please try again."},
                )
            if not allowed:
                return JSONResponse(
                    status_code=429,
                    content={"detail": "Too many authentication attempts. Please wait a minute and try again."},
                )

        allowed, _ = self.limiter.check_limit(
            bucket_key=f"rl:api:{client_ip}:{window_bucket}",
            limit=settings.RATE_LIMIT_REQUESTS_PER_MINUTE,
            window_seconds=60,
            fail_closed=False,
        )
        if not allowed:
            return JSONResponse(
                status_code=429,
                content={"detail": "Rate limit exceeded. Please wait a moment and try again."},
            )

        return await call_next(request)
