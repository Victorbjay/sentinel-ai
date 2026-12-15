from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import text
from app.core.database import get_db
from app.core.security import is_signing_key_configured
from app.services.embeddings import FALLBACK_BACKEND, embedding_backend

router = APIRouter()


@router.get("/health")
async def health_check(db: AsyncSession = Depends(get_db)):
    """Verifies API status, database connectivity with pgvector, and which embedding backend is live."""
    db_status = "healthy"
    pgvector_status = "disabled"
    try:
        # Check basic query
        await db.execute(text("SELECT 1;"))
        # Check pgvector extension
        res = await db.execute(text("SELECT extname FROM pg_extension WHERE extname = 'vector';"))
        if res.scalar():
            pgvector_status = "active"
    except Exception as e:
        db_status = f"unhealthy: {str(e)}"

    backend = embedding_backend()
    degraded = backend == FALLBACK_BACKEND

    return {
        "status": "degraded" if degraded else "online",
        "service": "Sently AI",
        "database": db_status,
        "pgvector": pgvector_status,
        "embeddings": backend,
        "signing_key_configured": is_signing_key_configured(),
        "warning": (
            "Semantic embedding model is not loaded; clustering and rule matching are disabled "
            "and every claim is routed to human review."
            if degraded else None
        ),
        "mode": "electoral_monitoring",
    }
