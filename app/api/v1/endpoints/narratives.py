from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from sqlalchemy.orm import selectinload
from typing import List
from app.core.config import settings
from app.core.database import get_db
from app.core.limiter import limiter
from app.core.security import verify_reviewer_key
from app.models.narrative import NarrativeCluster
from app.schemas.narrative import NarrativeCreate, NarrativeRead, NarrativeDetail
from app.services.embeddings import generate_embedding_async, semantic_model_available

router = APIRouter()


@router.post("/", response_model=NarrativeRead, status_code=201)
@limiter.limit(settings.RATE_LIMIT_INGEST)
async def create_narrative(
    request: Request,
    payload: NarrativeCreate,
    db: AsyncSession = Depends(get_db),
    _auth: str = Depends(verify_reviewer_key),
):
    """Creates a new narrative cluster with semantic centroid embedding (accredited reviewers only)."""
    centroid_embedding = (
        await generate_embedding_async(f"{payload.title} {payload.description}")
        if semantic_model_available()
        else None
    )
    cluster = NarrativeCluster(
        title=payload.title,
        description=payload.description,
        threat_level=payload.threat_level,
        centroid_embedding=centroid_embedding,
    )
    db.add(cluster)
    await db.flush()
    await db.refresh(cluster)
    return cluster


@router.get("/", response_model=List[NarrativeRead])
async def list_narratives(
    limit: int = Query(50, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
):
    """Retrieves active narrative clusters ordered by volume and velocity."""
    query = select(NarrativeCluster).order_by(
        NarrativeCluster.volume_count.desc(),
        NarrativeCluster.velocity_score.desc(),
    ).limit(limit)

    result = await db.scalars(query)
    return result.all()


@router.get("/{narrative_id}", response_model=NarrativeDetail)
async def get_narrative_detail(narrative_id: int, db: AsyncSession = Depends(get_db)):
    """Retrieves a narrative cluster along with all its clustered claims."""
    query = (
        select(NarrativeCluster)
        .options(selectinload(NarrativeCluster.claims))
        .where(NarrativeCluster.id == narrative_id)
    )
    cluster = (await db.scalars(query)).first()
    if not cluster:
        raise HTTPException(status_code=404, detail="Narrative cluster not found")
    return cluster
