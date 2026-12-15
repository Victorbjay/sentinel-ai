from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from slowapi.errors import RateLimitExceeded
from app.core.config import settings
from app.core.database import AsyncSessionLocal, init_db
from app.core.limiter import limiter, rate_limit_exceeded_handler
from app.core.security import warn_if_insecure_production_config
from app.services.knowledge_base import refresh_faq_embeddings_if_stale, seed_if_empty
from app.api.v1.router import api_router

STATIC_DIR = Path(__file__).resolve().parent / "static"

_STRICT_CSP = (
    "default-src 'self'; "
    "script-src 'self' 'unsafe-inline'; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; "
    "connect-src 'self'; "
    "object-src 'none'; "
    "base-uri 'self'; "
    "frame-ancestors 'none'"
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initializes database schema and extensions, then seeds/refreshes the INEC knowledge base."""
    warn_if_insecure_production_config()
    try:
        await init_db()
        async with AsyncSessionLocal() as session:
            if await seed_if_empty(session):
                print("[Startup] Knowledge base was empty; seeded verified INEC facts.")
            refreshed = await refresh_faq_embeddings_if_stale(session)
            if refreshed:
                print(f"[Startup] Refreshed multilingual embeddings for {refreshed} Voter FAQ records.")
    except Exception as e:
        print(f"[Warning] Failed to initialize DB during lifespan: {e}")
    yield


app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.VERSION,
    description="Sently AI: Real-Time Electoral Misinformation & Narrative Monitoring Engine (#AI4Elections Hackathon Track 1)",
    lifespan=lifespan,
)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, rate_limit_exceeded_handler)

# CORS middleware configuration
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    """Adds baseline HTTP security headers, strict CSP (non-docs), and no-store cache headers."""
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")

    path = request.url.path
    is_docs_route = (
        path.startswith("/docs")
        or path.startswith("/redoc")
        or path == "/openapi.json"
    )
    if not is_docs_route:
        response.headers.setdefault("Content-Security-Policy", _STRICT_CSP)

    if (
        path.startswith(f"{settings.API_V1_STR}/reviews")
        or path == f"{settings.API_V1_STR}/provenance/sign"
    ):
        response.headers["Cache-Control"] = "no-store"

    return response

# Include API v1 routes
app.include_router(api_router, prefix=settings.API_V1_STR)

if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/", include_in_schema=False)
async def dashboard():
    """Serves the low-bandwidth Sently AI Observer & Fact-Checker Console."""
    index_path = STATIC_DIR / "index.html"
    if index_path.exists():
        return FileResponse(str(index_path))
    return {"project": "Sently AI", "docs_url": "/docs"}


@app.get("/api/v1/info", tags=["Root"])
async def root_info():
    return {
        "project": "Sently AI",
        "description": "Automated Electoral Narrative & Misinformation Intelligence Engine",
        "track": "Track 1: AI and Trustworthy Electoral Information",
        "dashboard_url": "/",
        "docs_url": "/docs",
        "health_url": f"{settings.API_V1_STR}/health",
    }
