# API Reference: Sentinel-AI v0.2.0

Base URL: `http://localhost:8000` (local demo).  
Auth: Public read/ingestion endpoints; `X-Reviewer-Key` header (shared key or per-reviewer RBAC token via `REVIEWER_TOKENS`) required for Human-in-the-Loop adjudication (`POST /api/v1/reviews/`) and official provenance signing (`POST /api/v1/provenance/sign`).  
Format: JSON, UTF-8 (`multipart/form-data` for media uploads).

## Conventions
- **Errors:** Standard FastAPI `{"detail": "..."}`; rate-limited (`429`) responses also return `{"error": {"code": "rate_limit_exceeded", "message": "..."}}` with `Retry-After: 60`.
- **Rate limits:** `20/minute` on claim ingestion, media screening, and provenance signing; `60/minute` on fact vector search, provenance verification, and review submission.
- **Versioning:** `/api/v1`
- **Timestamps:** ISO 8601 (UTC)
- **Status codes:** `200 OK` | `201 Created` | `400 Bad Request` | `401 Unauthorized` | `404 Not Found` | `413 Payload Too Large` | `422 Unprocessable Entity` | `429 Too Many Requests`

---

## Endpoints

### `GET /api/v1/health`
Verifies API, PostgreSQL, and `pgvector` extension health.

**Response `200`**
```json
{
  "status": "online",
  "service": "Sentinel-AI",
  "database": "healthy",
  "pgvector": "active",
  "mode": "electoral_monitoring"
}
```

### `POST /api/v1/claims/`
Ingests a claim (max 2,000 characters), scrubs PII (NDPA 2023), detects language (`en`, `pcm`, `ha`, `yo`, `ig`), computes risk & priority triage score, assigns a semantic `NarrativeCluster`, cross-references official INEC rules via `pgvector`, and generates an explainability brief with confidence-based abstention.

**Request**
```json
{
  "raw_text": "Dem say BVAS don spoil for PU 014 Eti-Osa, make una go house!",
  "source_platform": "whatsapp_forward",
  "author_anonymized_id": "observer_01",
  "spread_score": 88,
  "synthetic_media_attached": false
}
```
| Field | Type | Required | Description |
|---|---|---|---|
| `raw_text` | string | yes | Claim text (5 to 2,000 chars) |
| `source_platform` | string | no | Source channel (`whatsapp_forward`, `x_twitter`, etc.) |
| `author_anonymized_id` | string | no | Reporter tag (emails/digits are hashed via `blake2b`) |
| `spread_score` | integer | no | Estimated viral spread index (`0` to `100`) |
| `synthetic_media_attached` | boolean | no | Whether media is attached (`+0.12` triage boost) |

**Response `201`**
Returns `ClaimWithVerification` with `status: "pending_human_review"`, `matched_facts`, `explanation` (`confidence_score`, `should_abstain`, `multilingual_clarifications`, `guardrail_notice`), and `recommended_action`.

### `GET /api/v1/claims/` & `GET /api/v1/claims/{claim_id}` & `GET /api/v1/claims/stats`
- `GET /api/v1/claims/?status=...&cluster_id=...&sort_by=priority|recent&limit=50&offset=0`: Lists triaged claims.
- `GET /api/v1/claims/{claim_id}`: Full claim detail with RAG matches and explainability brief.
- `GET /api/v1/claims/stats`: Aggregate KPI counts (`total_claims`, `pending_human_review`, `total_clusters`, `urgent_threats`).

### `POST /api/v1/claims/screen-media`
Track 1D + 1C screening assistant for uploaded image artifacts (`<= 5 MB`). Validates image integrity, extracts EXIF metadata, generates a C2PA-style SHA-256 provenance manifest, optionally extracts visible electoral text via Gemini Vision (if `GEMINI_API_KEY` is configured), and returns a human verification checklist without issuing an automated fake/real verdict.

### `POST /api/v1/provenance/sign` *(Auth Required)*
Track 1C Content Provenance: creates a signed C2PA-inspired SHA-256 + HMAC manifest for an official advisory or verified fact-check.

**Headers:** `X-Reviewer-Key: <reviewer-key-or-rbac-token>`
```json
{
  "text": "INEC confirms polls open at 8:30 AM and voters in the queue by 2:30 PM will vote.",
  "publisher": "INEC Voter Education Desk",
  "title": "Polling Hours Advisory",
  "source_url": "https://inecnigeria.org"
}
```

### `POST /api/v1/provenance/verify` & `POST /api/v1/provenance/verify-file`
Verifies text (`{"text": "...", "manifest": {...}}`) or uploaded binary media (`file` + `manifest_json` form field) against a Track 1C manifest, returning `"verified"`, `"tampered_content"`, `"invalid_signature"`, or `"malformed_manifest"`.

### `POST /api/v1/facts/search` & `GET /api/v1/facts/` & `POST /api/v1/facts/`
Queries authoritative Electoral Act 2022 and INEC Regulations in `pgvector` by cosine similarity (`min_similarity = 0.25`).

### `GET /api/v1/narratives/` & `GET /api/v1/narratives/{narrative_id}`
Lists semantic narrative clusters sorted by volume and velocity (`/hr`), and retrieves member claims for a cluster.

### `POST /api/v1/reviews/` *(Auth Required)* & `GET /api/v1/reviews/claim/{claim_id}`
Submits a human-in-the-loop verdict (`verified_true`, `debunked`, `misleading`, `inconclusive`) and records an immutable `HumanReviewAudit` entry bound to the verified reviewer credential.

### `POST /api/v1/simulate/run` & `POST /api/v1/simulate/reset`
Loads or resets the synthetic 7-claim multilingual demonstration feed (preserving seeded INEC rules).

---

## Privacy Notes
- URLs, emails, `@handles`, Nigerian phone numbers, and 11-digit IDs/NINs are scrubbed prior to storage.
- Reporter tags containing emails or phone numbers are irreversibly hashed via `blake2b`.
- All data in the demo repository is 100% synthetic or public INEC regulatory text; zero live electoral infrastructure is accessed.

## Changelog
| Version | Date | Change |
|---|---|---|
| `0.1.0` | `2026-11-26` | Initial FastAPI + pgvector prototype, Track 1A/1B/1D, Observer Console |
| `0.2.0` | `2026-11-28` | Multilingual FastEmbed upgrade, expanded 20-rule INEC KB, Track 1C provenance endpoints, rate limiting (`429`), RBAC tokens, and OWASP security headers |
