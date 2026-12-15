import logging
import re
from typing import List, Dict, Any, Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, or_
from app.models.verified_fact import VerifiedFact
from app.services.embeddings import generate_embedding_async, semantic_model_available
from app.services.nlp.multilingual import clean_and_normalize_text

logger = logging.getLogger(__name__)

_STOPWORDS = frozenset({
    "the", "and", "for", "are", "was", "were", "that", "this", "with", "from",
    "have", "has", "had", "not", "but", "you", "your", "our", "they", "them",
    "she", "his", "her", "say", "says", "said", "don", "dey", "make", "una",
    "all", "can", "will", "just", "what", "who", "how", "when", "where", "why",
    "been", "into", "about", "there", "their", "would", "could", "should",
    "very", "more", "some", "any", "did", "does", "doing", "out", "off",
    "url_redacted", "email_redacted", "phone_redacted", "id_redacted",
    "user_anonymized", "redacted",
})


def _extract_keyword_terms(query_text: str, normalized_query: str) -> List[str]:
    seen = set()
    terms: List[str] = []
    for token in re.findall(r"\w+", f"{query_text} {normalized_query}".lower()):
        if len(token) < 3 or token in _STOPWORDS or token.isdigit() or token in seen:
            continue
        seen.add(token)
        terms.append(token)
        if len(terms) >= 6:
            break
    return terms


async def search_relevant_facts(
    db: AsyncSession,
    query_text: str,
    top_k: int = 3,
    topic_filter: Optional[str] = None,
    query_embedding: Optional[List[float]] = None,
    min_similarity: float = 0.25,
) -> List[Dict[str, Any]]:
    """
    Searches verified electoral facts using pgvector cosine distance on semantic embeddings,
    returning ranked matches with similarity_score (0.0 to 1.0) and match_type.
    When the semantic model is unavailable or vector search yields no matches,
    falls back to stopword-filtered keyword matching honoring topic_filter.
    """
    normalized_query = clean_and_normalize_text(query_text) or query_text
    results: List[Dict[str, Any]] = []

    if semantic_model_available():
        query_vec = query_embedding
        if query_vec is None:
            query_vec = await generate_embedding_async(normalized_query)

        if query_vec is not None:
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
                        "match_type": "semantic",
                    })

                if results:
                    return results
            except Exception as exc:
                logger.warning("Vector RAG search failed, using keyword fallback: %s", exc)

    # Stopword-filtered keyword fallback for acronyms/terms or semantic-offline mode
    search_words = _extract_keyword_terms(query_text, normalized_query)
    if search_words:
        conditions = [
            or_(
                VerifiedFact.topic.ilike(f"%{w}%"),
                VerifiedFact.claim_summary.ilike(f"%{w}%"),
                VerifiedFact.official_fact.ilike(f"%{w}%"),
            )
            for w in search_words
        ]
        fallback_query = select(VerifiedFact).where(or_(*conditions))
        if topic_filter:
            fallback_query = fallback_query.where(VerifiedFact.topic.ilike(f"%{topic_filter}%"))
        fallback_query = fallback_query.limit(max(top_k * 3, 10))

        fallback_facts = (await db.scalars(fallback_query)).all()
        scored: List[Dict[str, Any]] = []
        for fact in fallback_facts:
            haystack = f"{fact.topic} {fact.claim_summary} {fact.official_fact}".lower()
            matched_terms = sum(1 for w in search_words if w in haystack)
            if matched_terms == 0:
                continue
            ratio = matched_terms / len(search_words)
            sim = round(min(0.42, 0.18 + 0.24 * ratio), 4)
            scored.append({
                "id": fact.id,
                "topic": fact.topic,
                "claim_summary": fact.claim_summary,
                "official_fact": fact.official_fact,
                "official_source": fact.official_source,
                "source_url": fact.source_url,
                "similarity_score": sim,
                "match_type": "keyword_fallback",
            })
        scored.sort(key=lambda item: item["similarity_score"], reverse=True)
        return scored[:top_k]

    return results
