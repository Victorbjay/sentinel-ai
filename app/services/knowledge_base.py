import csv
import json
import logging
import math
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.verified_fact import VerifiedFact
from app.services.embeddings import generate_embedding_async, semantic_model_available

logger = logging.getLogger(__name__)

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
INEC_FACTS_FILE = ROOT_DIR / "data" / "seeds" / "inec_verified_facts.json"
VOTER_FAQ_FILE = ROOT_DIR / "data" / "official" / "voter_info_faq_multilingual.csv"


def load_seed_facts() -> List[Dict[str, str]]:
    facts: List[Dict[str, str]] = []

    if INEC_FACTS_FILE.exists():
        with open(INEC_FACTS_FILE, "r", encoding="utf-8") as f:
            facts.extend(json.load(f))

    if VOTER_FAQ_FILE.exists():
        with open(VOTER_FAQ_FILE, "r", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                en_q = (row.get("en") or "").strip()
                ans = (row.get("answer_en") or "").strip() or en_q
                pcm = (row.get("pcm_draft") or "").strip()
                ha = (row.get("ha") or "").strip()
                yo = (row.get("yo") or "").strip()
                ig = (row.get("ig") or "").strip()
                topic = f"Voter FAQ: {row['topic'].replace('_', ' ').title()}"
                fact_text = f"{ans} (Pidgin: {pcm})" if pcm else ans
                multilingual_parts = [p for p in (topic, en_q, ans, pcm, ha, yo, ig) if p]
                facts.append({
                    "topic": topic,
                    "claim_summary": en_q,
                    "official_fact": fact_text,
                    "official_source": f"Official #AI4Elections Multilingual Voter FAQ ({row['faq_id']})",
                    "source_url": "https://inecnigeria.org",
                    "embedding_text": " | ".join(multilingual_parts),
                })

    return facts


async def _upsert_fact(session: AsyncSession, item: Dict[str, str]) -> str:
    embedding_source = item.get("embedding_text") or (
        f"{item['topic']}: {item['claim_summary']}. {item['official_fact']}"
    )
    embedding: Optional[List[float]] = (
        await generate_embedding_async(embedding_source)
        if semantic_model_available()
        else None
    )
    existing = (
        await session.scalars(
            select(VerifiedFact).where(
                VerifiedFact.topic == item["topic"],
                VerifiedFact.claim_summary == item["claim_summary"],
            )
        )
    ).first()

    if existing:
        existing.official_fact = item["official_fact"]
        existing.official_source = item["official_source"]
        existing.source_url = item.get("source_url")
        if embedding is not None:
            existing.embedding = embedding
        return "updated"

    session.add(
        VerifiedFact(
            topic=item["topic"],
            claim_summary=item["claim_summary"],
            official_fact=item["official_fact"],
            official_source=item["official_source"],
            source_url=item.get("source_url"),
            embedding=embedding,
        )
    )
    return "created"


def _cosine_similarity(vec_a: List[float], vec_b: List[float]) -> float:
    dot = sum(a * b for a, b in zip(vec_a, vec_b))
    na = math.sqrt(sum(a * a for a in vec_a))
    nb = math.sqrt(sum(b * b for b in vec_b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


async def refresh_faq_embeddings_if_stale(session: AsyncSession) -> int:
    """
    Idempotent startup helper: spot-checks FAQ-001 embedding against the multilingual
    embedding_text (en/pcm/ha/yo/ig). If stale or missing, refreshes the 20 Voter FAQ
    embeddings without touching non-FAQ records.
    """
    if not semantic_model_available():
        return 0

    faq_items = [item for item in load_seed_facts() if item["topic"].startswith("Voter FAQ:")]
    if not faq_items:
        return 0

    faq_001 = (
        await session.scalars(
            select(VerifiedFact).where(VerifiedFact.official_source.like("%(FAQ-001)%")).limit(1)
        )
    ).first()
    if faq_001 is None:
        return 0

    faq_001_item = next(
        (item for item in faq_items if "(FAQ-001)" in item["official_source"]),
        faq_items[0],
    )
    expected_vec = await generate_embedding_async(
        faq_001_item.get("embedding_text") or faq_001_item["official_fact"]
    )
    if faq_001.embedding is not None:
        stored_vec = list(faq_001.embedding)
        if len(stored_vec) == len(expected_vec) and _cosine_similarity(stored_vec, expected_vec) >= 0.99:
            return 0

    refreshed = 0
    for item in faq_items:
        row = (
            await session.scalars(
                select(VerifiedFact).where(
                    VerifiedFact.topic == item["topic"],
                    VerifiedFact.claim_summary == item["claim_summary"],
                )
            )
        ).first()
        if row is not None:
            row.embedding = await generate_embedding_async(
                item.get("embedding_text") or item["official_fact"]
            )
            refreshed += 1

    if refreshed:
        await session.commit()
        logger.info("Refreshed multilingual embeddings for %d Voter FAQ records.", refreshed)
    return refreshed


async def seed_verified_facts(session: AsyncSession) -> Tuple[int, int, int]:
    """Upserts every seed fact with a fresh embedding. Returns (created, updated, total)."""
    facts = load_seed_facts()
    created = updated = 0
    for item in facts:
        if await _upsert_fact(session, item) == "created":
            created += 1
        else:
            updated += 1
    await session.commit()
    return created, updated, len(facts)


async def count_verified_facts(session: AsyncSession) -> int:
    return (await session.scalar(select(func.count(VerifiedFact.id)))) or 0


async def seed_if_empty(session: AsyncSession) -> bool:
    """Seeds the knowledge base on a fresh database so the first claim has rules to match against."""
    if await count_verified_facts(session) > 0:
        return False
    created, _, total = await seed_verified_facts(session)
    logger.info("Knowledge base was empty; seeded %d of %d verified facts.", created, total)
    return True
