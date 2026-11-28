from fastapi import Request
from fastapi.responses import JSONResponse
from slowapi import Limiter
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address

limiter = Limiter(key_func=get_remote_address)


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
