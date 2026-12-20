import logging
from fastapi import Request, Response
from slowapi import Limiter
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded
from app.core.config import settings

logger = logging.getLogger(__name__)


def get_real_client_ip(request: Request) -> str:
    """
    Safely resolves the client IP address from request headers or socket.
    Prioritizes X-Forwarded-For if available, extracting the client IP.
    """
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        # First IP in X-Forwarded-For is client origin
        client_ip = forwarded.split(",")[0].strip()
        if client_ip:
            return client_ip
    if request.client and request.client.host:
        return request.client.host
    return "127.0.0.1"


def create_limiter() -> Limiter:
    """
    Creates a SlowAPI Limiter using in-memory storage so HTTP rate limiting
    does not consume external Redis command quotas.
    """
    return Limiter(
        key_func=get_real_client_ip,
        default_limits=["120/minute"],
        storage_uri="memory://",
    )


limiter = create_limiter()


def rate_limit_exceeded_handler(request: Request, exc: RateLimitExceeded) -> Response:
    from fastapi.responses import JSONResponse
    return JSONResponse(
        status_code=429,
        content={
            "detail": f"Terlalu banyak permintaan (Rate limit exceeded: {exc.detail}). Silakan coba beberapa saat lagi.",
            "error_type": "rate_limit_exceeded",
        },
        headers={"Retry-After": "60"},
    )
