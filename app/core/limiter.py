from fastapi import Request
from fastapi.responses import JSONResponse
from slowapi import Limiter
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address


def get_client_ip(request: Request) -> str:
    """
    Proxy-aware client IP extraction (e.g. Azure Container Apps Envoy)
    while preserving TestClient determinism when forwarding headers are absent.
    """
    envoy_ip = (request.headers.get("x-envoy-external-address") or "").strip()
    if envoy_ip and len(envoy_ip) <= 64:
        return envoy_ip

    forwarded_for = request.headers.get("x-forwarded-for") or ""
    if forwarded_for:
        candidate = forwarded_for.split(",")[0].strip()
        if candidate and len(candidate) <= 64 and not any(ch.isspace() for ch in candidate):
            return candidate

    real_ip = (request.headers.get("x-real-ip") or "").strip()
    if real_ip and len(real_ip) <= 64 and not any(ch.isspace() for ch in real_ip):
        return real_ip

    return get_remote_address(request)


limiter = Limiter(key_func=get_client_ip)


async def rate_limit_exceeded_handler(request: Request, exc: RateLimitExceeded) -> JSONResponse:
    """Returns a structured 429 JSON error matching API reference conventions."""
    detail = f"Rate limit exceeded: {exc.detail}"
    return JSONResponse(
        status_code=429,
        content={
            "detail": detail,
            "error": {
                "code": "rate_limit_exceeded",
                "message": detail,
            },
        },
        headers={"Retry-After": "60"},
    )
