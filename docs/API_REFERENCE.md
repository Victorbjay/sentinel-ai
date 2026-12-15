# API Reference: Sently AI v0.3.0

Base URL: `http://localhost:8000` (local demo).  
Auth: Public read and claim-ingestion endpoints; `X-Reviewer-Key` header (shared `REVIEWER_API_KEY` or per-reviewer RBAC token via `REVIEWER_TOKENS`) required for Human-in-the-Loop adjudication (`POST /api/v1/reviews/`), official provenance signing (`POST /api/v1/provenance/sign`), verified fact creation (`POST /api/v1/facts/`), and manual narrative cluster creation (`POST /api/v1/narratives/`).  
When `ENVIRONMENT=production` and both `REVIEWER_API_KEY` and `REVIEWER_TOKENS` are empty, authenticated endpoints fail closed with `503 Service Unavailable`.  
Format: JSON, UTF-8 (`multipart/form-data` for media and provenance file uploads).

## Conventions
- **Errors:** Standard FastAPI `{"detail": "..."}`; rate-limited (`429`) responses also return `{"error": {"code": "rate_limit_exceeded", "message": "..."}}` with `Retry-After: 60`.
- **Rate limits:** `RATE_LIMIT_INGEST` (`20/minute` default) on claim ingestion, media screening, provenance signing/file verification, fact creation, and narrative creation; `RATE_LIMIT_DEFAULT` (`60/minute` default) on fact vector search, text provenance verification, and review submission. Proxy-aware IP extraction supports `X-Forwarded-For` behind Azure Container Apps Envoy.
- **Versioning:** `/api/v1`
- **Timestamps:** ISO 8601 (UTC)
- **Status codes:** `200 OK` | `201 Created` | `400 Bad Request` | `401 Unauthorized` | `404 Not Found` | `413 Payload Too Large` | `422 Unprocessable Entity` | `429 Too Many Requests` | `503 Service Unavailable`

---

## Endpoints

### `GET /api/v1/health`
Verifies API, PostgreSQL, `pgvector` extension, ONNX embedding backend, and signing key configuration status.

**Response `200`**
```json
{
  "status": "online",
  "service": "Sently AI",
  "database": "healthy",
  "pgvector": "active",
  "embeddings": "fastembed:sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
  "signing_key_configured": true,
  "warning": null,
  "mode": "electoral_monitoring"
}
```
When the ONNX embedding model is unavailable (`embeddings: "fallback-hash"`), `status` is `"degraded"` and `warning` explains that clustering and semantic rule matching are disabled and all claims route to manual review.

### `GET /api/v1/info`
Returns service metadata (`"project": "Sently AI"`, track details, and `/`, `/docs`, `/api/v1/health` links).

### `POST /api/v1/claims/`
Ingests a claim (5 to 2,000 characters), scrubs PII on **both** `raw_text` and `cleaned_text` prior to database persistence (NDPA 2023), strips invisible/zero-width characters and normalizes Cyrillic homoglyphs, detects language (`en`, `pcm`, `ha`, `yo`, `ig`), computes risk & priority triage score, assigns a semantic `NarrativeCluster` via row-locked `pgvector` clustering (or routes to `"Unclustered (Semantic Model Offline)"` when degraded), cross-references official INEC rules via `pgvector` (`min_similarity = 0.25`), and generates an explainability brief with confidence-based abstention.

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
| `raw_text` | string | yes | Claim text (5 to 2,000 chars); URLs, emails, `@handles`, phones, and 11-digit NINs are scrubbed before storage |
| `source_platform` | string | no | Source channel (`whatsapp_forward`, `x_twitter`, etc.) |
| `author_anonymized_id` | string | no | Reporter tag (emails, formatted phone numbers, and `@handles` are hashed via `blake2b`) |
| `spread_score` | integer | no | Estimated viral spread index (`0` to `100`) |
| `synthetic_media_attached` | boolean | no | Whether media is attached (`+0.12` triage boost) |

**Response `201`**
Returns `ClaimWithVerification` with PII-scrubbed `raw_text` and `cleaned_text`, `status: "pending_human_review"`, `matched_facts`, `explanation` (`rationale`, `confidence_score`, `should_abstain`, `abstention_threshold`, `provenance`, `multilingual_clarifications` in all 5 languages `en`/`pcm`/`ha`/`yo`/`ig`, `guardrail_notice`), and `recommended_action`.
When `semantic_model_available()` is `false`, `confidence_score` is `0.0`, `should_abstain` is `true`, `matched_facts` is `[]`, and external LLM calls are skipped.

### `GET /api/v1/claims/` & `GET /api/v1/claims/{claim_id}` & `GET /api/v1/claims/stats`
- `GET /api/v1/claims/?status=...&cluster_id=...&language=...&search=...&sort_by=priority|recent&limit=50&offset=0`: Lists triaged claims with optional server-side filters:
  - `status`: `pending_human_review`, `under_review`, `debunked`, `misleading`, `verified_true`, `inconclusive`
  - `cluster_id`: integer `NarrativeCluster` ID
  - `language`: `en`, `pcm`, `ha`, `yo`, `ig`, `other`
  - `search`: case-insensitive text search across stored claims
  - `sort_by`: `priority` (default) or `recent`
- `GET /api/v1/claims/{claim_id}`: Full claim detail with RAG matches and explainability brief.
- `GET /api/v1/claims/stats`: Aggregate KPI counts (`total_claims`, `pending_human_review`, `total_clusters`, `urgent_threats`).

### `POST /api/v1/claims/screen-media`
Track 1D + 1C screening assistant for uploaded image artifacts (`<= 5 MB` streamed in bounded chunks; returns `413` if exceeded). Validates image integrity with a `25,000,000` pixel decompression-bomb cap, derives canonical MIME type from Pillow, extracts non-GPS EXIF metadata, generates a C2PA-style SHA-256 provenance manifest, optionally extracts visible electoral text via Azure OpenAI (`gpt-4o-mini`) or Gemini 2.0 Flash Vision, and returns a human verification checklist without issuing an automated fake/real verdict.

**Metadata Fields (`metadata`)**
- `filename`, `size_bytes`, `sha256`, `sha256_prefix`, `format`, `mime_type`, `dimensions`
- `has_exif`, `software_tag`, `exif_summary`
- `perceptual_hash`: 64-bit `dhash` hex digest for cross-platform duplicate/recycled flyer correlation
- `has_gps_metadata`: boolean indicating EXIF `GPSInfo` presence (raw GPS coordinates are never exposed)
- `ai_markers`: list of detected PNG text chunks and raw XMP/C2PA/editing software markers (`trainedAlgorithmicMedia`, `c2pa`, `jumbf`, `Midjourney`, `DALL-E`, `Stable Diffusion`, `Adobe Firefly`, `ComfyUI`, `Canva`, `Photoshop`, `GIMP`)
- `ela_summary`: optional advisory Error Level Analysis (`ela_mean_diff`, `ela_p95_diff`) computed on a downsampled (`<= 1024x1024`) JPEG Q=90 working copy (advisory inspection cue only; never an automated fake/real verdict)

### `POST /api/v1/provenance/sign` *(Auth Required — `X-Reviewer-Key`, `RATE_LIMIT_INGEST`)*
Track 1C Content Provenance: creates a signed C2PA-inspired SHA-256 + HMAC manifest (`sently-c2pa-lite/1.0`, `urn:sently:c2pa:...`, `sently.electoral_provenance`, `sently.signer`) for an official advisory or verified fact-check. Returns `Cache-Control: no-store`.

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
Verifies text (`{"text": "...", "manifest": {...}}`) or uploaded binary media (`file` `<= 5 MB` streamed + `manifest_json` form field) against a Track 1C manifest, returning `"verified"`, `"tampered_content"`, `"invalid_signature"`, or `"malformed_manifest"`. Supports both `sently.*` and legacy `sentinel.*` assertion labels for backward compatibility.

### `POST /api/v1/facts/search` & `GET /api/v1/facts/` & `POST /api/v1/facts/`
- `POST /api/v1/facts/search` (`RATE_LIMIT_DEFAULT`): Queries authoritative Electoral Act 2022 and INEC Regulations in `pgvector` by cosine similarity (`min_similarity = 0.25`, `match_type: "semantic"`). When the semantic model is offline or vector search yields no matches, falls back to stopword-filtered keyword matching honoring `topic_filter` (`match_type: "keyword_fallback"`).
- `GET /api/v1/facts/`: Lists seeded/registered verified facts.
- `POST /api/v1/facts/` *(Auth Required — `X-Reviewer-Key`, `RATE_LIMIT_INGEST`)*: Adds a new verified electoral fact and generates its 384-d semantic embedding when the embedding model is available.

### `GET /api/v1/narratives/` & `GET /api/v1/narratives/{narrative_id}` & `POST /api/v1/narratives/`
- `GET /api/v1/narratives/`: Lists semantic narrative clusters sorted by volume and velocity (`/hr`).
- `GET /api/v1/narratives/{narrative_id}`: Retrieves a cluster and its member claims.
- `POST /api/v1/narratives/` *(Auth Required — `X-Reviewer-Key`, `RATE_LIMIT_INGEST`)*: Creates a narrative cluster and computes its `centroid_embedding` when the semantic model is available so future claims can cluster against it.

### `POST /api/v1/reviews/` *(Auth Required — `X-Reviewer-Key`, `RATE_LIMIT_DEFAULT`)* & `GET /api/v1/reviews/claim/{claim_id}`
- `POST /api/v1/reviews/`: Submits a human-in-the-loop verdict (`verified_true`, `debunked`, `misleading`, `inconclusive`), rejects whitespace-only `reviewer_name` or `rationale` (`422`), and records an immutable `HumanReviewAudit` entry bound to the verified reviewer credential (including the state transition in `action_taken`). Sets `Cache-Control: no-store`.
- `GET /api/v1/reviews/claim/{claim_id}`: Returns chronological audit records for a claim.

### `POST /api/v1/simulate/run` & `POST /api/v1/simulate/reset`
Loads or resets the synthetic 7-claim multilingual demonstration feed (preserving seeded INEC rules). When the semantic model is offline, simulated claims cleanly abstain (`embedding = None`) without storing hash vectors.

---

## Privacy Notes
- URLs (`[URL_REDACTED]`), emails, `@handles`, Nigerian phone numbers (`+234`, `234`, `0`, and hyphenated/spaced variants), and 11-digit IDs/NINs are scrubbed from **both** `raw_text` and `cleaned_text` prior to database persistence (zero-width characters are stripped before PII matching).
- Reporter tags containing emails, phone numbers, or `@handles` are irreversibly hashed via `blake2b`.
- All data in the demo repository is 100% synthetic or public INEC regulatory text; zero live electoral infrastructure is accessed.

## Changelog
| Version | Date | Change |
|---|---|---|
| `0.1.0` | `2026-11-26` | Initial FastAPI + pgvector prototype, Track 1A/1B/1D, Observer Console |
| `0.2.0` | `2026-11-28` | Multilingual FastEmbed upgrade, expanded 20-rule INEC KB, Track 1C provenance endpoints, rate limiting (`429`), RBAC tokens, and OWASP security headers |
| `0.3.0` | `2026-12-15` | Rebranded to **Sently AI**; pre-storage `raw_text` & `cleaned_text` PII scrubbing; bidirectional threat patterns; semantic-offline clean abstention & stopword-safe RAG (`min_similarity = 0.25`); multilingual FAQ indexing (`ha`/`yo`/`ig`); Track 1D `dhash`/AI markers/downsampled ELA/GPS privacy check; dual-compat `sently.*`/`sentinel.*` provenance; auth on `POST /facts/` & `POST /narratives/` + production `503` fail-closed RBAC; server-side `language` & `search` filters on `GET /claims/`; 3-tab Observer Console upgrades |
