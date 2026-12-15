from urllib.parse import parse_qs, urlencode, urlparse, urlunparse
import logging
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy import text
from typing import AsyncGenerator, Dict, Any, Tuple
from app.core.config import settings

logger = logging.getLogger(__name__)


def _prepare_asyncpg_url(raw_url: str) -> Tuple[str, Dict[str, Any]]:
    """
    Normalizes standard PostgreSQL URLs (e.g. Neon, Render) for SQLAlchemy + asyncpg:
    - Rewrites postgres:// or postgresql:// to postgresql+asyncpg://
    - Strips libpq-only query params (sslmode, channel_binding) and passes ssl='require' via connect_args.
    """
    url = raw_url.strip()
    if url.startswith("postgres://"):
        url = "postgresql+asyncpg://" + url[len("postgres://"):]
    elif url.startswith("postgresql://"):
        url = "postgresql+asyncpg://" + url[len("postgresql://"):]

    parsed = urlparse(url)
    params = parse_qs(parsed.query, keep_blank_values=True)
    sslmode = (params.pop("sslmode", [""])[0] or "").lower()
    params.pop("channel_binding", None)

    connect_args: Dict[str, Any] = {}
    if sslmode in ("require", "verify-ca", "verify-full") or "neon.tech" in (parsed.hostname or ""):
        connect_args["ssl"] = "require"

    clean_query = urlencode({k: v[0] for k, v in params.items()})
    clean_url = urlunparse(parsed._replace(query=clean_query))
    return clean_url, connect_args


_db_url, _connect_args = _prepare_asyncpg_url(settings.DATABASE_URL)

# Create async engine
engine = create_async_engine(
    _db_url,
    echo=settings.DEBUG,
    future=True,
    pool_pre_ping=True,
    connect_args=_connect_args,
)

# Async session factory
AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)


class Base(DeclarativeBase):
    """Base model class with automatic naming conventions."""
    pass


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """Dependency that yields an async database session."""
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


async def init_db() -> None:
    """Initialize pgvector extension, create tables, and apply lightweight vector column migrations."""
    async with engine.begin() as conn:
        # Enable pgvector extension
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector;"))
        # Create tables
        await conn.run_sync(Base.metadata.create_all)
        # Ensure vector columns exist if upgrading an existing database volume
        dim = settings.EMBEDDING_DIMENSION
        await conn.execute(text(f"ALTER TABLE claims ADD COLUMN IF NOT EXISTS embedding vector({dim});"))
        await conn.execute(text("ALTER TABLE claims ADD COLUMN IF NOT EXISTS spread_score INTEGER DEFAULT 0;"))
        await conn.execute(text("ALTER TABLE claims ADD COLUMN IF NOT EXISTS synthetic_media_attached BOOLEAN DEFAULT FALSE;"))
        await conn.execute(text("ALTER TABLE claims ADD COLUMN IF NOT EXISTS triage_priority FLOAT DEFAULT 0.0;"))
        await conn.execute(text(f"ALTER TABLE narratives ADD COLUMN IF NOT EXISTS centroid_embedding vector({dim});"))

        # Optional HNSW vector indexes — isolated in savepoints so unsupported pgvector builds never abort startup
        hnsw_statements = [
            "CREATE INDEX IF NOT EXISTS idx_claims_embedding_hnsw ON claims USING hnsw (embedding vector_cosine_ops);",
            "CREATE INDEX IF NOT EXISTS idx_narratives_centroid_hnsw ON narratives USING hnsw (centroid_embedding vector_cosine_ops);",
            "CREATE INDEX IF NOT EXISTS idx_verified_facts_embedding_hnsw ON verified_facts USING hnsw (embedding vector_cosine_ops);",
        ]
        for stmt in hnsw_statements:
            try:
                async with conn.begin_nested():
                    await conn.execute(text(stmt))
            except Exception as exc:
                logger.warning("Skipping optional HNSW index (%s): %s", stmt, exc)
