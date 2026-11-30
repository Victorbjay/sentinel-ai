import re
from typing import List, Dict, Any, Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, or_
from app.models.verified_fact import VerifiedFact
from app.services.embeddings import generate_embedding
from app.services.nlp.multilingual import clean_and_normalize_text


async def search_relevant_facts(
    db: AsyncSession,
    query_text: str,
    top_k: int = 3,
    topic_filter: Optional[str] = None,
    query_embedding: Optional[List[float]] = None,
    min_similarity: float = 0.22,
) -> List[Dict[str, Any]]:
    """
    Searches verified electoral facts using pgvector cosine distance on semantic embeddings,
    returning ranked matches with similarity_score (0.0 to 1.0).
    Falls back to keyword matching if vector search yields no matches.
    """
    normalized_query = clean_and_normalize_text(query_text) or query_text
    query_vec = query_embedding or generate_embedding(normalized_query)

    results: List[Dict[str, Any]] = []
    try:
        distance_expr = VerifiedFact.embedding.cosine_distance(query_vec)
        query = select(VerifiedFact, distance_expr.label("distance")).where(
            VerifiedFact.embedding.is_not(None)
        )
        if topic_filter:
            query = query.where(VerifiedFact.topic.ilike(f"%{topic_filter}%"))

        query = query.order_by(distance_expr).limit(top_k)
        rows = (await db.execute(query)).all()

        for fact, distance in rows:
            similarity = round(max(0.0, 1.0 - float(distance)), 4) if distance is not None else 0.0
            if similarity < min_similarity:
                continue
            results.append({
                "id": fact.id,
                "topic": fact.topic,
                "claim_summary": fact.claim_summary,
                "official_fact": fact.official_fact,
                "official_source": fact.official_source,
                "source_url": fact.source_url,
                "similarity_score": similarity,
            })

        if results:
            return results
    except Exception:
        pass

    # Keyword fallback for short acronyms/terms (e.g. "BVAS", "IReV", "PVC")
    search_words = [w for w in re.findall(r"\w+", f"{query_text} {normalized_query}".lower()) if len(w) >= 3][:4]
    if search_words:
        conditions = [
            or_(
                VerifiedFact.topic.ilike(f"%{w}%"),
                VerifiedFact.claim_summary.ilike(f"%{w}%"),
                VerifiedFact.official_fact.ilike(f"%{w}%"),
            )
            for w in search_words
        ]
        fallback_query = select(VerifiedFact).where(or_(*conditions)).limit(top_k)
        fallback_facts = (await db.scalars(fallback_query)).all()
        for fact in fallback_facts:
            results.append({
                "id": fact.id,
                "topic": fact.topic,
                "claim_summary": fact.claim_summary,
                "official_fact": fact.official_fact,
                "official_source": fact.official_source,
                "source_url": fact.source_url,
                "similarity_score": 0.45,
            })

    return results
