import io
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import pytest
from fastapi.testclient import TestClient
from PIL import Image, PngImagePlugin
from sqlalchemy.dialects import postgresql

from app.core.config import settings
from app.core.database import get_db
from app.core.limiter import limiter
from app.core.security import authenticate_reviewer_token
from app.main import app
from app.models.claim import Claim, ClaimLanguage, ClaimStatus
from app.models.narrative import NarrativeCluster, ThreatLevel
from app.models.review import HumanReviewAudit
from app.models.verified_fact import VerifiedFact
from app.schemas.claim import ClaimCreate, ClaimRead, ClaimWithVerification
from app.services import clustering, explainer, media_screening, rag
from app.services.nlp.multilingual import (
    clean_and_normalize_text,
    compute_claim_risk_score,
    pseudonymize_author,
    scrub_pii,
)
from app.services.provenance import (
    _sign_body,
    create_provenance_manifest,
    verify_provenance_manifest,
)

REPO_ROOT = Path(__file__).resolve().parent.parent


class _ScalarResult:
    def __init__(self, items: List[Any]):
        self._items = items

    def all(self) -> List[Any]:
        return list(self._items)

    def first(self) -> Optional[Any]:
        return self._items[0] if self._items else None


class _ExecuteResult:
    def __init__(self, rows: Optional[List[Any]] = None, scalar_value: Any = None):
        self._rows = rows or []
        self._scalar_value = scalar_value

    def all(self) -> List[Any]:
        return list(self._rows)

    def first(self) -> Optional[Any]:
        return self._rows[0] if self._rows else None

    def scalar(self) -> Any:
        return self._scalar_value


class FakeAsyncSession:
    """In-memory async session stub for deterministic, Postgres-free API & service tests."""

    def __init__(
        self,
        claims: Optional[List[Claim]] = None,
        facts: Optional[List[VerifiedFact]] = None,
        narratives: Optional[List[NarrativeCluster]] = None,
    ):
        self.claims: List[Claim] = list(claims or [])
        self.facts: List[VerifiedFact] = list(facts or [])
        self.narratives: List[NarrativeCluster] = list(narratives or [])
        self.reviews: List[HumanReviewAudit] = []
        self.added: List[Any] = []
        self.executed_sql: List[str] = []
        self._next_id = 100

    def get_bind(self):
        return None

    def add(self, obj: Any) -> None:
        self.added.append(obj)
        now = datetime.now(timezone.utc)
        if getattr(obj, "id", None) is None:
            self._next_id += 1
            obj.id = self._next_id
        if hasattr(obj, "created_at") and getattr(obj, "created_at", None) is None:
            obj.created_at = now
        if hasattr(obj, "updated_at") and getattr(obj, "updated_at", None) is None:
            obj.updated_at = now

        if isinstance(obj, Claim):
            self.claims.append(obj)
        elif isinstance(obj, VerifiedFact):
            self.facts.append(obj)
        elif isinstance(obj, NarrativeCluster):
            if obj.volume_count is None:
                obj.volume_count = 1
            if obj.velocity_score is None:
                obj.velocity_score = 1.0
            if obj.is_active is None:
                obj.is_active = True
            self.narratives.append(obj)
        elif isinstance(obj, HumanReviewAudit):
            self.reviews.append(obj)

    async def flush(self) -> None:
        return None

    async def refresh(self, obj: Any) -> None:
        return None

    async def commit(self) -> None:
        return None

    async def rollback(self) -> None:
        return None

    async def close(self) -> None:
        return None

    async def get(self, model: Any, ident: int) -> Optional[Any]:
        if model is Claim:
            return next((c for c in self.claims if c.id == ident), None)
        if model is NarrativeCluster:
            return next((n for n in self.narratives if n.id == ident), None)
        if model is VerifiedFact:
            return next((f for f in self.facts if f.id == ident), None)
        return None

    def _compile_sql(self, stmt: Any) -> str:
        try:
            sql = str(
                stmt.compile(
                    dialect=postgresql.dialect(),
                    compile_kwargs={"literal_binds": True},
                )
            )
        except Exception:
            sql = str(stmt)
        self.executed_sql.append(sql)
        return sql

    async def execute(self, stmt: Any) -> _ExecuteResult:
        sql = self._compile_sql(stmt)
        sql_low = sql.lower()
        if "select 1" in sql_low:
            return _ExecuteResult(scalar_value=1)
        if "pg_extension" in sql_low:
            return _ExecuteResult(scalar_value="vector")
        return _ExecuteResult(rows=[])

    async def scalars(self, stmt: Any) -> _ScalarResult:
        sql = self._compile_sql(stmt)
        sql_low = sql.lower()

        if "from verified_facts" in sql_low:
            matched = list(self.facts)
            if "verified_facts.topic ilike" in sql_low:
                # Filter by topic when topic_filter is present
                for f in list(matched):
                    if f.topic.lower() not in sql_low and "bvas" in sql_low and "bvas" not in f.topic.lower():
                        matched.remove(f)
            return _ScalarResult(matched)

        if "from narratives" in sql_low:
            active = [n for n in self.narratives if n.is_active]
            if "unclustered (semantic model offline)" in sql_low:
                active = [n for n in active if n.title == clustering.OFFLINE_CLUSTER_TITLE]
            return _ScalarResult(active)

        if "from human_review_audits" in sql_low:
            return _ScalarResult(list(self.reviews))

        if "from claims" in sql_low:
            if "claims.author_anonymized_id" in sql_low and "sim_anon_%" in sql_low:
                return _ScalarResult(
                    [c.author_anonymized_id for c in self.claims if (c.author_anonymized_id or "").startswith("sim_anon_")]
                )
            items = list(self.claims)
            for lang in ClaimLanguage:
                if f"claims.language = '{lang.name}'" in sql or f"claims.language = '{lang.value}'" in sql:
                    items = [c for c in items if c.language == lang]
                    break
            return _ScalarResult(items)

        return _ScalarResult([])


@pytest.fixture
def override_db():
    def _apply(session: FakeAsyncSession):
        async def _dep():
            yield session

        app.dependency_overrides[get_db] = _dep
        return session

    yield _apply
    app.dependency_overrides.clear()
    limiter.reset()


def _make_png_bytes(
    size=(64, 64),
    color=(14, 165, 233),
    text_chunks: Optional[Dict[str, str]] = None,
) -> bytes:
    buf = io.BytesIO()
    img = Image.new("RGB", size, color=color)
    pnginfo = None
    if text_chunks:
        pnginfo = PngImagePlugin.PngInfo()
        for k, v in text_chunks.items():
            pnginfo.add_text(k, v)
    img.save(buf, format="PNG", pnginfo=pnginfo)
    return buf.getvalue()


def _make_jpeg_with_exif_gps() -> bytes:
    buf = io.BytesIO()
    img = Image.new("RGB", (64, 64), color=(15, 23, 42))
    exif = Image.Exif()
    exif[305] = "Adobe Photoshop 25.0"  # Software
    exif[34853] = {1: "N", 2: (6.0, 31.0, 28.0), 3: "E", 4: (3.0, 22.0, 45.0)}  # GPSInfo
    img.save(buf, format="JPEG", exif=exif.tobytes())
    return buf.getvalue()


# ---------------------------------------------------------------------------
# 1. NDPA 2023 Pre-Storage PII Scrubbing
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "raw_input,forbidden_substrings,expected_token",
    [
        ("Call +2348012345678 for polling update", ["+2348012345678", "8012345678"], "[PHONE_REDACTED]"),
        ("Reach +234 801 234 5678 now", ["234 801 234 5678", "801 234"], "[PHONE_REDACTED]"),
        ("Text +234-801-234-5678 or 0801-234-5678", ["+234-801-234-5678", "0801-234-5678"], "[PHONE_REDACTED]"),
        ("Line 0801 234 5678 is busy", ["0801 234 5678"], "[PHONE_REDACTED]"),
        ("Email john\u200b.doe@example.com about PU 014", ["john", "doe@example.com"], "[EMAIL_REDACTED]"),
        ("NIN 123456\u200b78901 leaked by @pol\u200bling_spy", ["12345678901", "polling_spy"], "[ID_REDACTED]"),
        ("https://fake-inec.example/results/ec8a", ["fake-inec.example"], "[URL_REDACTED]"),
        ("\u200b\u2060   \u00ad", ["\u200b", "\u2060", "\u00ad"], "[REDACTED]"),
    ],
)
def test_ndpa_scrub_pii_variants(raw_input, forbidden_substrings, expected_token):
    scrubbed = scrub_pii(raw_input)
    assert scrubbed
    assert expected_token in scrubbed
    for secret in forbidden_substrings:
        assert secret not in scrubbed


@pytest.mark.parametrize(
    "author_id",
    [
        "+234 801-234-5678",
        "0801-234-5678",
        "@leaker_handle",
        "observer\u200b@example.com",
    ],
)
def test_pseudonymize_author_hashes_formatted_pii(author_id):
    tagged = pseudonymize_author(author_id)
    assert tagged is not None
    assert tagged.startswith("anon_")
    assert "@" not in tagged
    assert "801" not in tagged


def test_post_claim_persists_scrubbed_raw_text_and_pseudonymized_author(override_db, monkeypatch):
    session = override_db(FakeAsyncSession())
    monkeypatch.setattr("app.api.v1.endpoints.claims.semantic_model_available", lambda: False)
    monkeypatch.setattr("app.services.clustering.semantic_model_available", lambda: False)
    monkeypatch.setattr("app.services.explainer.semantic_model_available", lambda: False)

    client = TestClient(app)
    resp = client.post(
        "/api/v1/claims/",
        json={
            "raw_text": "Contact +234 801-234-5678 or john\u200b.doe@example.com NIN 12345678901 @witness1 https://fake.example/x",
            "author_anonymized_id": "+234 801 234 5678",
            "source_platform": "whatsapp_forward",
        },
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["status"] == "pending_human_review"
    assert "[PHONE_REDACTED]" in data["raw_text"]
    assert "[EMAIL_REDACTED]" in data["raw_text"]
    assert "[ID_REDACTED]" in data["raw_text"]
    assert "[URL_REDACTED]" in data["raw_text"]
    assert "@user_anonymized" in data["raw_text"]
    assert "801-234-5678" not in data["raw_text"]
    assert "john" not in data["raw_text"]
    assert "12345678901" not in data["raw_text"]
    assert data["author_anonymized_id"].startswith("anon_")

    persisted = session.claims[-1]
    assert persisted.raw_text == data["raw_text"]
    assert "801-234-5678" not in persisted.raw_text
    assert persisted.embedding is None

    url_only = client.post("/api/v1/claims/", json={"raw_text": "https://t.me/fake_inec_results"})
    assert url_only.status_code == 201
    assert url_only.json()["raw_text"] == "[URL_REDACTED]"
    assert session.claims[-1].raw_text == "[URL_REDACTED]"


def test_scrub_pii_expansion_beyond_2000_chars_serializes_in_claim_schemas(override_db, monkeypatch):
    """Regression: <=2000-char claims packed with @a handles/+234 phones expand >2000 chars after scrubbing."""
    payload_text = " ".join(["@a"] * 250 + ["+2348012345678"] * 50)
    assert len(payload_text) <= 2000

    scrubbed = scrub_pii(payload_text)
    assert len(scrubbed) > 2000
    assert "@a" not in scrubbed
    assert "8012345678" not in scrubbed

    created_schema = ClaimCreate(raw_text=payload_text)
    assert len(created_schema.raw_text) <= 2000

    now = datetime.now(timezone.utc)
    claim_obj = Claim(
        id=999,
        raw_text=scrubbed,
        cleaned_text=clean_and_normalize_text(scrubbed),
        source_platform="whatsapp_forward",
        language=ClaimLanguage.ENGLISH,
        status=ClaimStatus.PENDING_HUMAN_REVIEW,
        risk_score=0.2,
        spread_score=0,
        synthetic_media_attached=False,
        triage_priority=0.12,
        created_at=now,
        updated_at=now,
    )
    read_model = ClaimRead.model_validate(claim_obj)
    verify_model = ClaimWithVerification.model_validate(claim_obj)
    assert len(read_model.raw_text) > 2000
    assert len(verify_model.raw_text) > 2000

    override_db(FakeAsyncSession())
    monkeypatch.setattr("app.api.v1.endpoints.claims.semantic_model_available", lambda: False)
    monkeypatch.setattr("app.services.clustering.semantic_model_available", lambda: False)
    monkeypatch.setattr("app.services.explainer.semantic_model_available", lambda: False)

    client = TestClient(app)
    post_resp = client.post("/api/v1/claims/", json={"raw_text": payload_text})
    assert post_resp.status_code == 201
    assert len(post_resp.json()["raw_text"]) > 2000

    list_resp = client.get("/api/v1/claims/")
    assert list_resp.status_code == 200
    assert len(list_resp.json()[0]["raw_text"]) > 2000


# ---------------------------------------------------------------------------
# 2. Track 1A Bidirectional Threat Patterns & Homoglyph Defense
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "claim_text",
    [
        "Voting has been moved to next week in Surulere LGA, share to warn others.",
        "The election in Ikeja has been postponed until next Saturday.",
        "Polls in Eti-Osa LGA have been cancelled by INEC officials.",
        # Cyrillic confusables (\u043e='о', \u0430='а', \u0435='е') + zero-width \u00ad / \u2060
        "V\u043eting h\u0430s b\u0435en m\u043eved t\u043e n\u0435xt w\u0435ek in Alimosho LGA!",
        "BV\u0410S\u00ad d\u043en sp\u043eil f\u043er PU 014, I\u2060-Re-V h\u0430cked!",
    ],
)
def test_bidirectional_threat_patterns_and_homoglyph_defense(claim_text):
    cleaned = clean_and_normalize_text(claim_text)
    assert "\u00ad" not in cleaned
    assert "\u2060" not in cleaned
    assert compute_claim_risk_score(claim_text, cleaned) >= 0.85


# ---------------------------------------------------------------------------
# 3. Abstention & Semantic-Offline Mode
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_explainer_abstains_cleanly_when_semantic_offline_or_no_match(monkeypatch):
    llm_called = False

    async def _fail_if_called(*args, **kwargs):
        nonlocal llm_called
        llm_called = True
        return "Ungrounded LLM claim"

    monkeypatch.setattr(explainer, "_try_azure_openai_rationale", _fail_if_called)
    monkeypatch.setattr(explainer, "_try_gemini_rationale", _fail_if_called)
    monkeypatch.setattr(explainer, "semantic_model_available", lambda: False)

    offline_brief = await explainer.generate_explainability_brief(
        cleaned_text="BVAS issue reported",
        language=ClaimLanguage.ENGLISH,
        risk_score=0.90,
        matched_facts=[
            {
                "topic": "BVAS Accreditation",
                "official_fact": "BVAS is mandatory.",
                "official_source": "Electoral Act 2022",
                "similarity_score": 0.91,
            }
        ],
    )
    assert offline_brief["confidence_score"] == 0.0
    assert offline_brief["should_abstain"] is True
    assert offline_brief["provenance"] == []
    assert llm_called is False
    assert set(offline_brief["multilingual_clarifications"].keys()) == {"en", "pcm", "ha", "yo", "ig"}
    assert "Sently AI" in offline_brief["guardrail_notice"]

    monkeypatch.setattr(explainer, "semantic_model_available", lambda: True)
    no_match_brief = await explainer.generate_explainability_brief(
        cleaned_text="Unrecognized claim",
        language=ClaimLanguage.HAUSA,
        risk_score=0.80,
        matched_facts=[],
    )
    assert no_match_brief["should_abstain"] is True
    assert no_match_brief["confidence_score"] <= 0.35
    assert llm_called is False
    assert set(no_match_brief["multilingual_clarifications"].keys()) == {"en", "pcm", "ha", "yo", "ig"}


def test_health_reports_degraded_when_semantic_model_unavailable(override_db, monkeypatch):
    override_db(FakeAsyncSession())
    monkeypatch.setattr("app.api.v1.endpoints.health.embedding_backend", lambda: "fallback-hash")

    client = TestClient(app)
    resp = client.get("/api/v1/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "degraded"
    assert body["service"] == "Sently AI"
    assert body["embeddings"] == "fallback-hash"
    assert body["warning"]


@pytest.mark.asyncio
async def test_clustering_and_rag_degrade_safely_when_semantic_offline(monkeypatch):
    bvas_fact = VerifiedFact(
        id=1,
        topic="BVAS Accreditation",
        claim_summary="BVAS failed in polling unit",
        official_fact="Manual override is not allowed when BVAS is unavailable.",
        official_source="INEC Guidelines",
        embedding=[0.1] * 384,
    )
    other_fact = VerifiedFact(
        id=2,
        topic="Collation",
        claim_summary="Form EC8A collation rule",
        official_fact="Collation follows Form EC8A results.",
        official_source="Electoral Act 2022",
        embedding=[0.2] * 384,
    )
    session = FakeAsyncSession(facts=[bvas_fact, other_fact])

    monkeypatch.setattr(clustering, "semantic_model_available", lambda: False)
    monkeypatch.setattr(rag, "semantic_model_available", lambda: False)

    claim = Claim(
        id=10,
        raw_text="BVAS down at PU 002",
        cleaned_text="Bimodal Voter Accreditation System down at Polling Unit 002",
        source_platform="whatsapp_forward",
        language=ClaimLanguage.ENGLISH,
        status=ClaimStatus.PENDING_HUMAN_REVIEW,
        risk_score=0.85,
        embedding=None,
    )
    cluster, is_new = await clustering.assign_claim_to_narrative(session, claim, None)
    assert is_new is True
    assert cluster.title == clustering.OFFLINE_CLUSTER_TITLE
    assert cluster.centroid_embedding is None
    assert not any("cosine" in sql.lower() or "<=>" in sql for sql in session.executed_sql)

    # Stopwords alone must NOT produce spurious keyword matches
    stopword_hits = await rag.search_relevant_facts(session, "the and for say", top_k=3)
    assert stopword_hits == []

    # Keyword search honors topic_filter and marks match_type='keyword_fallback'
    bvas_hits = await rag.search_relevant_facts(
        session, "BVAS accreditation problem", top_k=3, topic_filter="BVAS"
    )
    assert len(bvas_hits) == 1
    assert bvas_hits[0]["match_type"] == "keyword_fallback"
    assert bvas_hits[0]["topic"] == "BVAS Accreditation"


def test_facts_search_and_simulate_when_semantic_offline(override_db, monkeypatch):
    bvas_fact = VerifiedFact(
        id=1,
        topic="BVAS Accreditation",
        claim_summary="BVAS device breakdown",
        official_fact="INEC replaces malfunctioning BVAS units rather than using manual lists.",
        official_source="Electoral Act 2022",
    )
    session = override_db(FakeAsyncSession(facts=[bvas_fact]))

    monkeypatch.setattr(rag, "semantic_model_available", lambda: False)
    monkeypatch.setattr("app.api.v1.endpoints.simulate.semantic_model_available", lambda: False)
    monkeypatch.setattr(clustering, "semantic_model_available", lambda: False)

    client = TestClient(app)
    search_resp = client.post("/api/v1/facts/search", json={"query_text": "BVAS broken", "top_k": 3})
    assert search_resp.status_code == 200
    assert search_resp.json()["results"][0]["match_type"] == "keyword_fallback"

    sim_resp = client.post(
        "/api/v1/simulate/run",
        headers={"X-Reviewer-Key": settings.REVIEWER_API_KEY},
    )
    assert sim_resp.status_code == 200
    sim_data = sim_resp.json()
    assert sim_data["simulated_count"] > 0
    assert all(item["top_matched_fact"] is None for item in sim_data["items"])
    assert all(c.embedding is None for c in session.claims)


# ---------------------------------------------------------------------------
# 4. RBAC, Auth & Rate-Limit / Audit Integrity
# ---------------------------------------------------------------------------


def test_write_endpoints_require_auth_and_fail_closed_in_production(override_db, monkeypatch):
    session = override_db(FakeAsyncSession())
    client = TestClient(app)

    # Unauthenticated writes rejected with 401
    assert (
        client.post(
            "/api/v1/facts/",
            json={
                "topic": "BVAS",
                "claim_summary": "BVAS rules",
                "official_fact": "BVAS is mandatory under Section 47(2).",
                "official_source": "Electoral Act 2022",
            },
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/api/v1/narratives/",
            json={"title": "Test Cluster", "description": "Test narrative description", "threat_level": "low"},
        ).status_code
        == 401
    )

    # Valid reviewer key succeeds with 201 and generates centroid_embedding for narrative
    fact_ok = client.post(
        "/api/v1/facts/",
        headers={"X-Reviewer-Key": settings.REVIEWER_API_KEY},
        json={
            "topic": "BVAS",
            "claim_summary": "BVAS accreditation rule",
            "official_fact": "BVAS is mandatory under Section 47(2).",
            "official_source": "Electoral Act 2022",
        },
    )
    assert fact_ok.status_code == 201

    nar_ok = client.post(
        "/api/v1/narratives/",
        headers={"X-Reviewer-Key": settings.REVIEWER_API_KEY},
        json={"title": "BVAS Rumor", "description": "Claims about BVAS failure", "threat_level": "medium"},
    )
    assert nar_ok.status_code == 201
    assert session.narratives[-1].centroid_embedding is not None

    # Fail-closed 503 in production when both REVIEWER_API_KEY and REVIEWER_TOKENS are empty
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "REVIEWER_API_KEY", "")
    monkeypatch.setattr(settings, "REVIEWER_TOKENS", "")

    from fastapi import HTTPException

    with pytest.raises(HTTPException) as exc:
        authenticate_reviewer_token("any-key")
    assert exc.value.status_code == 503

    assert (
        client.post(
            "/api/v1/facts/",
            json={
                "topic": "BVAS",
                "claim_summary": "BVAS rules",
                "official_fact": "BVAS is mandatory under Section 47(2).",
                "official_source": "Electoral Act 2022",
            },
        ).status_code
        == 503
    )
    assert (
        client.post(
            "/api/v1/narratives/",
            json={"title": "Blocked", "description": "Should fail closed in prod", "threat_level": "low"},
        ).status_code
        == 503
    )


def test_whitespace_validation_and_review_audit_transition(override_db, monkeypatch):
    claim = Claim(
        id=42,
        raw_text="Dem say BVAS don spoil for PU 014",
        cleaned_text="Dem say Bimodal Voter Accreditation System don spoil for Polling Unit 014",
        source_platform="whatsapp_forward",
        language=ClaimLanguage.PIDGIN,
        status=ClaimStatus.PENDING_HUMAN_REVIEW,
        risk_score=0.85,
        triage_priority=0.8,
    )
    session = override_db(FakeAsyncSession(claims=[claim]))
    monkeypatch.setattr(settings, "REVIEWER_TOKENS", "tok_lead:lead_fact_checker:Amina")
    client = TestClient(app)

    # Whitespace-only ClaimCreate rejected with 422
    assert client.post("/api/v1/claims/", json={"raw_text": "       "}).status_code == 422

    # Whitespace-only HumanReviewCreate fields rejected with 422
    for bad_payload in [
        {"claim_id": 42, "reviewer_name": "   ", "verdict": "debunked", "rationale": "Checked against INEC IReV."},
        {"claim_id": 42, "reviewer_name": "Amina", "verdict": "debunked", "rationale": "      "},
        {"claim_id": 42, "reviewer_name": "Amina", "reviewer_role": "   ", "verdict": "debunked", "rationale": "Valid rationale"},
        {"claim_id": 42, "reviewer_name": "Amina", "verdict": "debunked", "rationale": "Valid rationale", "action_taken": "   "},
    ]:
        resp = client.post("/api/v1/reviews/", headers={"X-Reviewer-Key": "tok_lead"}, json=bad_payload)
        assert resp.status_code == 422

    # Valid review records state transition in action_taken & Cache-Control: no-store
    ok = client.post(
        "/api/v1/reviews/",
        headers={"X-Reviewer-Key": "tok_lead"},
        json={
            "claim_id": 42,
            "reviewer_name": "Ignored Form Name",
            "verdict": "debunked",
            "rationale": "Cross-checked with official INEC Form EC8A on IReV.",
            "action_taken": "published_counter_brief",
        },
    )
    assert ok.status_code == 201
    assert ok.headers.get("Cache-Control") == "no-store"
    body = ok.json()
    assert body["reviewer_name"] == "Amina"
    assert body["reviewer_role"] == "lead_fact_checker"
    assert body["action_taken"] == "pending_human_review->debunked:published_counter_brief"
    assert claim.status == ClaimStatus.DEBUNKED
    assert session.reviews[-1].action_taken == "pending_human_review->debunked:published_counter_brief"


# ---------------------------------------------------------------------------
# 5. Server-Side Filtering on GET /api/v1/claims/
# ---------------------------------------------------------------------------


def test_list_claims_server_side_language_and_search_filters(override_db):
    now = datetime.now(timezone.utc)
    ha_claim = Claim(
        id=1,
        raw_text="Jami'an zabe sun rufe akwati tun karfe 2:30",
        cleaned_text="Jami'an zabe sun rufe akwati tun karfe 2:30",
        source_platform="facebook_public",
        language=ClaimLanguage.HAUSA,
        status=ClaimStatus.PENDING_HUMAN_REVIEW,
        risk_score=0.85,
        spread_score=40,
        synthetic_media_attached=False,
        triage_priority=0.62,
        created_at=now,
        updated_at=now,
    )
    en_claim = Claim(
        id=2,
        raw_text="IReV portal is online",
        cleaned_text="INEC Result Viewing Portal is online",
        source_platform="web_news",
        language=ClaimLanguage.ENGLISH,
        status=ClaimStatus.PENDING_HUMAN_REVIEW,
        risk_score=0.2,
        spread_score=10,
        synthetic_media_attached=False,
        triage_priority=0.15,
        created_at=now,
        updated_at=now,
    )
    session = override_db(FakeAsyncSession(claims=[ha_claim, en_claim]))
    client = TestClient(app)

    resp = client.get("/api/v1/claims/?language=ha&search=akwati")
    assert resp.status_code == 200
    items = resp.json()
    assert len(items) == 1
    assert items[0]["language"] == "ha"
    assert "akwati" in items[0]["raw_text"]

    compiled = session.executed_sql[-1].lower()
    assert "claims.language =" in compiled
    assert "ilike" in compiled
    assert "%akwati%" in compiled


# ---------------------------------------------------------------------------
# 6. Track 1C Dual-Compat Provenance & Bounded Uploads
# ---------------------------------------------------------------------------


def test_provenance_dual_compat_and_malformed_rejection():
    text = "INEC confirms polls open at 8:30 AM nationwide."
    sently_manifest = create_provenance_manifest(text, publisher="INEC Press")
    assert sently_manifest["manifest_version"] == "sently-c2pa-lite/1.0"
    assert sently_manifest["manifest_id"].startswith("urn:sently:c2pa:")
    assert "Sently AI" in sently_manifest["claim_generator"]
    assert sently_manifest["assertions"][1]["label"] == "sently.electoral_provenance"
    assert verify_provenance_manifest(text, sently_manifest)["verified"] is True

    # Construct a legacy sentinel.* manifest signed with the same SECRET_KEY
    legacy_body = {
        "manifest_version": "sentinel-c2pa-lite/1.0",
        "manifest_id": "urn:sentinel:c2pa:legacy1234",
        "claim_generator": "Sentinel-AI Provenance Engine (Track 1C)",
        "content_sha256": sently_manifest["content_sha256"],
        "issued_at": sently_manifest["issued_at"],
        "assertions": [
            {
                "label": "sentinel.electoral_provenance",
                "data": {"publisher": "Legacy INEC Desk", "asset_type": "text/plain"},
            }
        ],
    }
    legacy_manifest = {**legacy_body, "signature_alg": "HMAC-SHA256", "signature": _sign_body(legacy_body)}
    legacy_ok = verify_provenance_manifest(text, legacy_manifest)
    assert legacy_ok["verified"] is True
    assert legacy_ok["publisher"] == "Legacy INEC Desk"

    # Malformed manifest & unsupported signature_alg
    assert verify_provenance_manifest(text, ["not-a-dict"])["status"] == "malformed_manifest"  # type: ignore[arg-type]
    assert verify_provenance_manifest(text, {"manifest_version": "1"})["status"] == "malformed_manifest"
    bad_alg = {**sently_manifest, "signature_alg": "MD5"}
    assert verify_provenance_manifest(text, bad_alg)["status"] == "malformed_manifest"


def test_provenance_verify_file_rejects_oversized_upload_with_413():
    limiter.reset()
    client = TestClient(app)
    oversized = b"A" * (5 * 1024 * 1024 + 1)
    resp = client.post(
        "/api/v1/provenance/verify-file",
        files={"file": ("big.bin", oversized, "application/octet-stream")},
        data={"manifest_json": "{}"},
    )
    assert resp.status_code == 413
    limiter.reset()


# ---------------------------------------------------------------------------
# 7. Track 1D Synthetic Media Screening
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_media_screening_forensic_cues_gps_privacy_and_decompression_bomb(monkeypatch):
    # PNG with AI generator marker in text chunk
    ai_png = _make_png_bytes(
        text_chunks={"parameters": "Prompt: ballot flyer, Model: Stable Diffusion XL", "Software": "ComfyUI"}
    )
    res_png = await media_screening.screen_media_artifact(ai_png, "flyer.png", "image/png")
    meta = res_png["metadata"]
    assert len(meta["perceptual_hash"]) == 16
    assert any("Stable Diffusion" in m or "ComfyUI" in m for m in meta["ai_markers"])
    assert meta["ela_summary"] is not None
    assert "ela_mean_diff" in meta["ela_summary"] and "ela_p95_diff" in meta["ela_summary"]
    assert "Sently AI" in " ".join(res_png["verification_checklist"])
    assert "human" in res_png["guardrail_notice"].lower()

    # JPEG with EXIF GPSInfo: must flag has_gps_metadata without leaking coordinates
    gps_jpg = _make_jpeg_with_exif_gps()
    res_jpg = await media_screening.screen_media_artifact(gps_jpg, "photo.jpg", "image/jpeg")
    assert res_jpg["metadata"]["has_gps_metadata"] is True
    serialized = json.dumps(res_jpg)
    assert "GPSInfo" not in json.dumps(res_jpg["metadata"]["exif_summary"])
    assert "31.0" not in serialized
    assert any("GPS" in cue and "withheld" in cue for cue in res_jpg["automated_cues"])
    assert "Photoshop" in res_jpg["metadata"]["ai_markers"]

    # Decompression bomb protection
    monkeypatch.setattr(media_screening, "MAX_IMAGE_PIXELS", 1000)
    with pytest.raises(ValueError, match="pixel limit|decompression"):
        media_screening.inspect_image_metadata(_make_png_bytes(size=(50, 50)), "bomb.png")


def test_screen_media_endpoint_rejects_oversized_413_and_bomb_400(monkeypatch):
    limiter.reset()
    client = TestClient(app)

    oversized = b"B" * (5 * 1024 * 1024 + 1)
    r413 = client.post(
        "/api/v1/claims/screen-media",
        files={"file": ("huge.png", oversized, "image/png")},
    )
    assert r413.status_code == 413

    monkeypatch.setattr(media_screening, "MAX_IMAGE_PIXELS", 1000)
    r400 = client.post(
        "/api/v1/claims/screen-media",
        files={"file": ("bomb.png", _make_png_bytes(size=(50, 50)), "image/png")},
    )
    assert r400.status_code == 400
    limiter.reset()


# ---------------------------------------------------------------------------
# 8. Sently AI Rebrand, UI Contracts & Security Headers
# ---------------------------------------------------------------------------


def test_sently_rebrand_ui_contracts_headers_and_docs(override_db):
    override_db(FakeAsyncSession())
    client = TestClient(app)

    dash = client.get("/")
    assert dash.status_code == 200
    csp = dash.headers.get("Content-Security-Policy", "")
    assert "img-src 'self' data:" in csp
    for expected in (
        "Sently AI",
        "Verify an Official Statement",
        'closedby="any"',
        'id="tab-btn-queue"',
        'id="tab-btn-submit"',
        'id="tab-btn-facts"',
        'id="status-filter"',
        'value="under_review"',
        'value="inconclusive"',
    ):
        assert expected in dash.text

    info = client.get("/api/v1/info")
    assert info.status_code == 200
    assert info.json()["project"] == "Sently AI"

    health = client.get("/api/v1/health")
    assert health.status_code == 200
    assert health.json()["service"] == "Sently AI"

    docs_resp = client.get("/docs")
    assert docs_resp.status_code == 200
    assert "Content-Security-Policy" not in docs_resp.headers

    signed = client.post(
        "/api/v1/provenance/sign",
        headers={"X-Reviewer-Key": settings.REVIEWER_API_KEY},
        json={"text": "Official INEC update on polling hours.", "publisher": "INEC"},
    )
    assert signed.status_code == 200
    assert signed.headers.get("Cache-Control") == "no-store"

    reviews_get = client.get("/api/v1/reviews/claim/1")
    assert reviews_get.status_code == 200
    assert reviews_get.headers.get("Cache-Control") == "no-store"


def test_branding_assets_and_preserved_infra_identifiers():
    assert (REPO_ROOT / "app" / "static" / "sently-logo.svg").exists()
    assert not (REPO_ROOT / "app" / "static" / "sentinel-logo.svg").exists()

    arch = (REPO_ROOT / "docs" / "ARCHITECTURE.md").read_text(encoding="utf-8")
    assert "rg-ai4elections-team-Sently" in arch
    assert "sentinel-ai-app" in arch

    # docker-compose.yml only bind-mounts ./app, ./data, ./docs, ./scripts, ./tests;
    # enforce root branding/docs checks whenever running on host/CI or rebuilt image.
    if (REPO_ROOT / "branding" / "sently-ai-logo-navy.svg").exists() or not Path("/.dockerenv").exists():
        assert (REPO_ROOT / "branding" / "sently-ai-logo-navy.svg").exists()
        assert (REPO_ROOT / "branding" / "sently-ai-logo-white.svg").exists()
        assert not (REPO_ROOT / "branding" / "sentinel-ai-logo-navy.svg").exists()
        assert not (REPO_ROOT / "branding" / "sentinel-ai-logo-white.svg").exists()
        readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
        docker_wf = (REPO_ROOT / ".github" / "workflows" / "docker-publish.yml").read_text(encoding="utf-8")
        assert "Victorbjay/sentinel-ai" in readme
        assert "ghcr.io/victorbjay/sentinel-ai" in docker_wf
