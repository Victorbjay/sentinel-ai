# System Architecture: Sently AI

## 1. High-Level Architecture

Sently AI is built for low-resource, high-reliability deployment on **Azure Container Apps** (`sentinel-ai-app` in `rg-ai4elections-team-Sently`, `0.5 CPU / 1 Gi`, port `8000`) backed by **Neon PostgreSQL 16 + `pgvector`** (and mirrored locally via Docker Compose `sentinel_api` + `sentinel_postgres`).

```mermaid
flowchart TB
    subgraph Clients["Clients & Channels"]
        UI["3-Tab Observer Console (/)"]
        API_CLIENTS["Tipline Bots / Partner Feeds (/api/v1)"]
    end

    subgraph FastAPI["FastAPI Async Backend (Python 3.11+)"]
        INGEST["Pre-Storage PII Scrubber, Homoglyph & De-obfuscation\n(multilingual.py)"]
        TRIAGE["Track 1A Priority Triage\n(bidirectional patterns + spread + media)"]
        EMBED["Thread-Safe ONNX Multilingual Embeddings\n(paraphrase-multilingual-MiniLM-L12-v2, 384-d)"]
        CLUSTER["Track 1B Row-Locked Narrative Clustering\n(clustering.py)"]
        RAG["Vector RAG, Keyword Fallback & Abstention\n(rag.py + explainer.py)"]
        LLM["Optional Grounded Explainer & Vision\n(Azure OpenAI gpt-4o-mini -> Gemini 2.0 Flash -> Fallback)"]
        PROVENANCE["Track 1C Content Provenance\n(sently-c2pa-lite/1.0, dual-compat verifier)"]
        MEDIA["Track 1D Media Screener\n(25M px cap, dhash, XMP/PNG markers, 1024px ELA, GPS check)"]
        AUTH["Proxy-Aware Rate Limiter & Fail-Closed RBAC\n(slowapi + X-Reviewer-Key / REVIEWER_TOKENS)"]
    end

    subgraph Storage["PostgreSQL 16 + pgvector"]
        CLAIMS[("claims\n(scrubbed raw_text & cleaned_text, vector(384))")]
        NARRATIVES[("narratives\n(centroid_embedding vector(384))")]
        FACTS[("verified_facts\n(40 INEC rules + 5-lang FAQs, vector(384))")]
        REVIEWS[("human_reviews\n(Immutable Audit Log)")]
    end

    UI --> FastAPI
    API_CLIENTS --> FastAPI
    INGEST --> TRIAGE --> EMBED
    EMBED --> CLUSTER --> NARRATIVES
    EMBED --> RAG --> FACTS
    RAG --> LLM
    CLUSTER --> CLAIMS
    UI --> MEDIA
    UI --> PROVENANCE
    AUTH --> REVIEWS
```

## 2. Data Model & Storage Boundaries
- **`claims`:** Stores pre-scrubbed `raw_text` and `cleaned_text`, detected language (`en`, `pcm`, `ha`, `yo`, `ig`), `risk_score`, `spread_score`, `synthetic_media_attached`, `triage_priority`, 384-dim `embedding` (`None` when semantic model is offline), and `status` (always initialized as `pending_human_review`).
- **`narratives`:** Stores `NarrativeCluster` centroids (`centroid_embedding`), `volume_count`, `velocity_score`, and escalated `threat_level`. Cluster updates use row-level locking (`with_for_update()` on PostgreSQL) to prevent lost updates under concurrent ingestion.
- **`verified_facts`:** Stores 20 authoritative INEC Electoral Act 2022 rules plus 20 `#AI4Elections` multilingual voter FAQs with 384-dim `embedding` (indexed across `en`, `pcm`, `ha`, `yo`, and `ig`). Optional HNSW `pgvector` indexes are initialized inside isolated savepoints so unsupported `pgvector` builds never abort startup.
- **`human_reviews`:** Immutable audit trail of accredited reviewer decisions protected by `X-Reviewer-Key` / per-reviewer `REVIEWER_TOKENS` RBAC, recording state transitions in `action_taken`.

## 3. Configuration & LLM Fallback Chain
- **Embeddings (`app/services/embeddings.py`):** Thread-safe lazy singleton (`threading.Lock`) wrapping `fastembed` (`sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`, 384-d) with `asyncio.to_thread` offloading (`generate_embedding_async`) and optional `EMBEDDING_THREADS` cap for `0.5 CPU` containers.
- **LLM Providers (`app/services/explainer.py`, `app/services/media_screening.py`):**
  1. **Primary (when configured):** Azure OpenAI (`AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_API_KEY`, `AZURE_OPENAI_DEPLOYMENT`, `AZURE_OPENAI_API_VERSION`, defaulting to `gpt-4o-mini`).
  2. **Secondary (when configured):** Google Gemini 2.0 Flash (`GEMINI_API_KEY` passed via `x-goog-api-key` header, never in URL query strings).
  3. **Deterministic Grounded Fallback:** Zero-dependency template explanations grounded strictly in matched INEC rules. External LLM calls are **skipped** whenever `semantic_model_available()` is `False` or `should_abstain` is `True`.

## 4. Security, Privacy & Responsible AI Boundaries
- **NDPA 2023:** Zero-width characters are stripped prior to regex redaction so obfuscated PII cannot evade scrubbing. URLs (`[URL_REDACTED]`), emails, `@handles`, Nigerian phone numbers (including `+234` and formatted variants), and 11-digit IDs/NINs are scrubbed from **both** `raw_text` and `cleaned_text` before database persistence; reporter tags containing emails/digits/`@handles` are hashed via `blake2b`. Raw GPS EXIF coordinates are never surfaced.
- **Abuse & Transport Hardening:** Proxy-aware `slowapi` rate limiting (`RATE_LIMIT_INGEST` `20/min`, `RATE_LIMIT_DEFAULT` `60/min`), bounded `<= 5 MB` streaming uploads, `25M`-pixel decompression-bomb cap, canonical MIME derivation, `X-Reviewer-Key` on `/reviews/`, `/provenance/sign`, `/facts/` (`POST`), and `/narratives/` (`POST`), production `503` fail-closed auth when keys are unset, `Content-Security-Policy` (docs-compatible on `/docs*` and `/redoc*`), `Cache-Control: no-store` on auth/signing/review routes, and OWASP security headers (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`).
- **Human-in-the-Loop:** No automated result declaration, no automated fake/real media verdicts, and confidence-based abstention (`confidence < 0.48`, or `0.0` when semantic model is offline) defers uncertain claims to human observers.
- **No Live System Access:** Strictly isolated from live INEC BVAS/IReV/voter register infrastructure.
