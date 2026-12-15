import math
from datetime import datetime, timezone
from typing import List, Optional, Tuple
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.claim import Claim
from app.models.narrative import NarrativeCluster, ThreatLevel
from app.services.embeddings import semantic_model_available

# Cosine similarity threshold for joining an existing narrative cluster
SIMILARITY_THRESHOLD = 0.52
MAX_COSINE_DISTANCE = 1.0 - SIMILARITY_THRESHOLD
OFFLINE_CLUSTER_TITLE = "Unclustered (Semantic Model Offline)"


def _supports_row_locking(db: AsyncSession) -> bool:
    try:
        bind = db.get_bind()
        return getattr(getattr(bind, "dialect", None), "name", "") == "postgresql"
    except Exception:
        return False


def _normalize_vector(vec: List[float]) -> List[float]:
    norm = math.sqrt(sum(x * x for x in vec))
    if norm == 0:
        return vec
    return [x / norm for x in vec]


def _update_running_centroid(
    old_centroid: Optional[List[float]],
    new_embedding: List[float],
    old_count: int,
) -> List[float]:
    if not old_centroid or len(old_centroid) != len(new_embedding):
        return new_embedding
    total = old_count + 1
    updated = [
        (old_centroid[i] * old_count + new_embedding[i]) / total
        for i in range(len(new_embedding))
    ]
    return _normalize_vector(updated)


def _compute_threat_level(volume: int, risk_score: float) -> ThreatLevel:
    if volume >= 10 or (volume >= 4 and risk_score >= 0.8):
        return ThreatLevel.CRITICAL
    if volume >= 5 or risk_score >= 0.75:
        return ThreatLevel.HIGH
    if volume >= 2 or risk_score >= 0.5:
        return ThreatLevel.MEDIUM
    return ThreatLevel.LOW


def _derive_cluster_title(cleaned_text: str) -> str:
    """Generates a concise cluster title from the founding claim."""
    words = cleaned_text.strip().split()
    snippet = " ".join(words[:10])
    if len(words) > 10:
        snippet += "..."
    return snippet or "Emerging Electoral Narrative"


def _update_cluster_metrics(cluster: NarrativeCluster, claim_risk_score: float) -> None:
    old_count = cluster.volume_count or 1
    cluster.volume_count = old_count + 1

    created = cluster.created_at
    if created is not None:
        if created.tzinfo is None:
            created = created.replace(tzinfo=timezone.utc)
        hours_elapsed = max((datetime.now(timezone.utc) - created).total_seconds() / 3600.0, 0.25)
    else:
        hours_elapsed = 1.0
    cluster.velocity_score = round(cluster.volume_count / hours_elapsed, 2)

    candidate_threat = _compute_threat_level(cluster.volume_count, claim_risk_score)
    tier_order = {
        ThreatLevel.LOW: 0,
        ThreatLevel.MEDIUM: 1,
        ThreatLevel.HIGH: 2,
        ThreatLevel.CRITICAL: 3,
    }
    if tier_order[candidate_threat] > tier_order[cluster.threat_level]:
        cluster.threat_level = candidate_threat


async def assign_claim_to_narrative(
    db: AsyncSession,
    claim: Claim,
    claim_embedding: Optional[List[float]],
) -> Tuple[NarrativeCluster, bool]:
    """
    Finds the nearest active NarrativeCluster in pgvector.
    If within SIMILARITY_THRESHOLD, attaches the claim and updates centroid/metrics.
    Otherwise creates a new NarrativeCluster.
    When semantic embeddings are unavailable, assigns to an offline holding cluster
    with centroid_embedding=None without polluting vector centroids.

    Returns (cluster, is_new_cluster).
    """
    use_lock = _supports_row_locking(db)

    if claim_embedding is None or not semantic_model_available():
        offline_stmt = (
            select(NarrativeCluster)
            .where(
                NarrativeCluster.is_active.is_(True),
                NarrativeCluster.title == OFFLINE_CLUSTER_TITLE,
            )
            .order_by(NarrativeCluster.id.asc())
            .limit(1)
        )
        if use_lock:
            offline_stmt = offline_stmt.with_for_update().execution_options(populate_existing=True)

        offline_cluster = (await db.scalars(offline_stmt)).first()
        if offline_cluster is not None:
            _update_cluster_metrics(offline_cluster, claim.risk_score)
            claim.cluster_id = offline_cluster.id
            await db.flush()
            return offline_cluster, False

        offline_cluster = NarrativeCluster(
            title=OFFLINE_CLUSTER_TITLE,
            description=(
                "Holding cluster for claims ingested while the semantic embedding model is offline. "
                "Requires manual analyst triage."
            ),
            threat_level=_compute_threat_level(1, claim.risk_score),
            volume_count=1,
            velocity_score=1.0,
            is_active=True,
            centroid_embedding=None,
        )
        db.add(offline_cluster)
        await db.flush()
        await db.refresh(offline_cluster)
        claim.cluster_id = offline_cluster.id
        await db.flush()
        return offline_cluster, True

    distance_expr = NarrativeCluster.centroid_embedding.cosine_distance(claim_embedding)
    stmt = (
        select(NarrativeCluster, distance_expr.label("distance"))
        .where(
            NarrativeCluster.is_active.is_(True),
            NarrativeCluster.centroid_embedding.is_not(None),
        )
        .order_by(distance_expr)
        .limit(1)
    )
    row = (await db.execute(stmt)).first()

    if row is not None and row.distance is not None and row.distance <= MAX_COSINE_DISTANCE:
        cluster: NarrativeCluster = row[0]
        if use_lock:
            locked_stmt = (
                select(NarrativeCluster)
                .where(NarrativeCluster.id == cluster.id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
            locked = (await db.scalars(locked_stmt)).first()
            if locked is not None:
                cluster = locked

        old_count = cluster.volume_count or 1
        cluster.centroid_embedding = _update_running_centroid(
            list(cluster.centroid_embedding) if cluster.centroid_embedding is not None else None,
            claim_embedding,
            old_count,
        )
        _update_cluster_metrics(cluster, claim.risk_score)

        claim.cluster_id = cluster.id
        await db.flush()
        return cluster, False

    # Create new narrative cluster
    new_cluster = NarrativeCluster(
        title=_derive_cluster_title(claim.cleaned_text),
        description=f"Narrative cluster initialized from {claim.source_platform} ({claim.language.value}): {claim.cleaned_text}",
        threat_level=_compute_threat_level(1, claim.risk_score),
        volume_count=1,
        velocity_score=1.0,
        is_active=True,
        centroid_embedding=claim_embedding,
    )
    db.add(new_cluster)
    await db.flush()
    await db.refresh(new_cluster)

    claim.cluster_id = new_cluster.id
    await db.flush()
    return new_cluster, True
