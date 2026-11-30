import csv
import json
import logging
from pathlib import Path
from typing import Dict, List, Tuple

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.verified_fact import VerifiedFact
from app.services.embeddings import generate_embedding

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
                ans = (row.get("answer_en") or "").strip() or (row.get("en") or "").strip()
                pcm = (row.get("pcm_draft") or "").strip()
                fact_text = f"{ans} (Pidgin: {pcm})" if pcm else ans
                facts.append({
                    "topic": f"Voter FAQ: {row['topic'].replace('_', ' ').title()}",
                    "claim_summary": row["en"],
                    "official_fact": fact_text,
                    "official_source": f"Official #AI4Elections Multilingual Voter FAQ ({row['faq_id']})",
                    "source_url": "https://inecnigeria.org",
                })

    return facts


async def _upsert_fact(session: AsyncSession, item: Dict[str, str]) -> str:
    embedding = generate_embedding(
        f"{item['topic']}: {item['claim_summary']}. {item['official_fact']}"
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
