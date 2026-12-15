import asyncio
from datetime import datetime, timezone
from typing import Any, List, Optional

import pytest
from sqlalchemy import text

from app.core.database import AsyncSessionLocal
from app.models.claim import Claim, ClaimLanguage, ClaimStatus
from app.models.narrative import NarrativeCluster, ThreatLevel
from app.services import clustering
from app.services.embeddings import generate_embedding


class _FakeRow:
    def __init__(self, cluster: NarrativeCluster, distance: float):
        self._cluster = cluster
        self.distance = distance

    def __getitem__(self, idx: int) -> Any:
        if idx == 0:
            return self._cluster
        if idx == 1:
            return self.distance
        raise IndexError(idx)


class _ExecuteRes:
    def __init__(self, row: Optional[_FakeRow]):
        self._row = row

    def first(self) -> Optional[_FakeRow]:
        return self._row


class _ScalarRes:
    def __init__(self, items: List[Any]):
        self._items = items

    def first(self) -> Optional[Any]:
        return self._items[0] if self._items else None


class _IdentityMapConcurrencySession:
    """
    Simulates SQLAlchemy AsyncSession identity-map behavior during a concurrent
    read-then-lock sequence:
    1. First execute() loads NarrativeCluster(volume_count=1) into the identity map.
    2. Another worker commits volume_count=5 in DB before the FOR UPDATE lock resolves.
    3. A subsequent scalars() only overwrites the cached ORM instance if
       execution_options(populate_existing=True) is set (or refresh() is called).
    """

    def __init__(self, cluster: NarrativeCluster, db_volume_after_concurrent_commit: int):
        self.cached_cluster = cluster
        self.db_volume = db_volume_after_concurrent_commit
        self.identity_loaded = False

    def get_bind(self):
        class _Dialect:
            name = "postgresql"

        class _Bind:
            dialect = _Dialect()

        return _Bind()

    async def execute(self, stmt: Any) -> _ExecuteRes:
        self.identity_loaded = True
        return _ExecuteRes(_FakeRow(self.cached_cluster, distance=0.05))

    async def scalars(self, stmt: Any) -> _ScalarRes:
        opts = getattr(stmt, "_execution_options", {}) or {}
        if opts.get("populate_existing") or not self.identity_loaded:
            self.cached_cluster.volume_count = self.db_volume
        return _ScalarRes([self.cached_cluster])

    async def refresh(self, obj: Any) -> None:
        if obj is self.cached_cluster:
            obj.volume_count = self.db_volume

    async def flush(self) -> None:
        return None


@pytest.mark.asyncio
async def test_assign_claim_refreshes_locked_cluster_over_identity_map(monkeypatch):
    """
    Regression test for lost updates in assign_claim_to_narrative():
    Acquiring FOR UPDATE after an unlocked similarity SELECT must refresh the
    ORM instance (e.g., populate_existing=True or db.refresh) so concurrent
    increments to volume_count and centroid_embedding are not overwritten.
    """
    monkeypatch.setattr(clustering, "semantic_model_available", lambda: True)

    emb = [1.0] + [0.0] * 383
    stale_cluster = NarrativeCluster(
        id=99,
        title="Existing Narrative",
        description="Test",
        threat_level=ThreatLevel.LOW,
        volume_count=1,
        velocity_score=1.0,
        is_active=True,
        centroid_embedding=emb,
        created_at=datetime.now(timezone.utc),
    )
    session = _IdentityMapConcurrencySession(stale_cluster, db_volume_after_concurrent_commit=5)
    claim = Claim(
        id=101,
        raw_text="BVAS down at Ward 1",
        cleaned_text="Bimodal Voter Accreditation System down at Ward 1",
        source_platform="whatsapp_forward",
        language=ClaimLanguage.ENGLISH,
        status=ClaimStatus.PENDING_HUMAN_REVIEW,
        risk_score=0.85,
        embedding=emb,
    )

    updated_cluster, is_new = await clustering.assign_claim_to_narrative(session, claim, emb)
    assert is_new is False
    assert updated_cluster.volume_count == 6


@pytest.mark.asyncio
async def test_live_postgres_concurrent_clustering_preserves_volume_count():
    """
    Integration regression test against live PostgreSQL+pgvector (skipped when DB is offline):
    6 concurrent workers joining the same NarrativeCluster must yield volume_count == 7.
    """
    try:
        async with AsyncSessionLocal() as probe_db:
            await probe_db.execute(text("SELECT 1"))
    except Exception:
        pytest.skip("Live PostgreSQL not reachable in this test environment.")

    emb = generate_embedding("Regression concurrency test BVAS ward 888")
    async with AsyncSessionLocal() as db:
        cluster = NarrativeCluster(
            title="Concurrency Regression Cluster",
            description="Regression probe",
            threat_level=ThreatLevel.LOW,
            volume_count=1,
            velocity_score=1.0,
            is_active=True,
            centroid_embedding=emb,
        )
        db.add(cluster)
        await db.commit()
        await db.refresh(cluster)
        cluster_id = cluster.id

    async def worker(i: int) -> tuple[int, int]:
        async with AsyncSessionLocal() as db:
            claim = Claim(
                raw_text=f"Concurrent regression claim {i}",
                cleaned_text=f"Concurrent regression claim {i}",
                source_platform="web_news",
                language=ClaimLanguage.ENGLISH,
                status=ClaimStatus.PENDING_HUMAN_REVIEW,
                risk_score=0.5,
                embedding=emb,
            )
            db.add(claim)
            await db.flush()
            assigned, _ = await clustering.assign_claim_to_narrative(db, claim, emb)
            await db.commit()
            return claim.id, assigned.id

    results = await asyncio.gather(*[worker(i) for i in range(6)])
    try:
        async with AsyncSessionLocal() as db:
            final_volume = (
                await db.execute(
                    text("SELECT volume_count FROM narratives WHERE id = :id"),
                    {"id": cluster_id},
                )
            ).scalar()
            joined_claims = (
                await db.execute(
                    text("SELECT COUNT(*) FROM claims WHERE cluster_id = :id"),
                    {"id": cluster_id},
                )
            ).scalar()
            assert joined_claims == 6
            assert final_volume == 7
    finally:
        async with AsyncSessionLocal() as db:
            cids = [r[0] for r in results]
            nids = list({r[1] for r in results} | {cluster_id})
            await db.execute(text("DELETE FROM claims WHERE id = ANY(:ids)"), {"ids": cids})
            await db.execute(text("DELETE FROM narratives WHERE id = ANY(:ids)"), {"ids": nids})
            await db.commit()
