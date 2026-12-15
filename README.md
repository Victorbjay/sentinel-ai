# Sently AI

[![CI](https://github.com/Victorbjay/sentinel-ai/actions/workflows/ci.yml/badge.svg)](https://github.com/Victorbjay/sentinel-ai/actions/workflows/ci.yml)

**Real-time election rumor intelligence for accredited observers.**  
Built for the #AI4Elections Hackathon, Track 1: AI and Trustworthy Electoral Information (Tracks 1A, 1B, 1C, and 1D).

Sently AI ingests election-related posts in English, Nigerian Pidgin, Hausa, Yoruba, and Igbo, clusters them into narratives, cross-references each one against Electoral Act 2022 and INEC regulations using vector search, screens uploaded election flyers and provenance seals, and places every claim in a human review queue. The AI triages; an accredited observer makes every verdict, and every verdict is written to an immutable audit trail.

**Highlights**

- Five Nigerian languages in one pipeline, with multilingual embeddings (`paraphrase-multilingual-MiniLM-L12-v2`, 384-d, thread-safe ONNX, runs offline)
- Semantic narrative clustering with `pgvector`: 300 synthetic claims collapse into 4 narratives (`98.7%` compression)
- Vector RAG (`min_similarity = 0.25`) against a 40-entry INEC knowledge base (20 Electoral Act 2022 rules + 20 5-language voter FAQs) with stopword-safe keyword fallback
- Confidence-based abstention: `55/55` (`100%`) unverifiable claims deferred to human review; clean `0.0` abstention when the semantic model is offline
- Track 1C content provenance (`sently-c2pa-lite/1.0` SHA-256 + HMAC manifests, backward-compatible with legacy `sentinel.*` seals) and Track 1D media screening (`dhash`, PNG/XMP AI markers, downsampled ELA advisory cues, GPS privacy check, `25M`-pixel decompression-bomb guard)
- NDPA 2023 scrubbing (`scrub_pii`) on both `raw_text` and `cleaned_text` before storage, per-reviewer RBAC (`503` fail-closed in production), proxy-aware rate limiting, CSP & OWASP security headers
- Low-bandwidth 3-tab observer console in plain HTML/CSS/JS tuned for `0.5 CPU / 1 Gi` Azure Container Apps + Neon PostgreSQL 16 (`pgvector`)

## Contents

- [Quick start (Docker)](#quick-start-docker)
- [Running without Docker](#running-without-docker)
- [Using the observer console](#using-the-observer-console)
- [What the pipeline returns](#what-the-pipeline-returns)
- [How it works](#how-it-works)
- [API](#api)
- [Configuration](#configuration)
- [Tests and evaluation](#tests-and-evaluation)
- [Project structure](#project-structure)
- [Security and responsible AI](#security-and-responsible-ai)
- [Documentation](#documentation)
- [Troubleshooting](#troubleshooting)
- [Team and license](#team-and-license)

## Quick start (Docker)

Prerequisites: Docker Desktop (or Docker Engine with the Compose plugin) and Git.

```bash
git clone https://github.com/Victorbjay/sentinel-ai.git
cd sentinel-ai
docker compose up -d --build
```

The first build takes a few minutes: it installs dependencies and downloads the multilingual embedding model into the image, so the running container never needs network access. The API container (`sentinel_api`) then waits for PostgreSQL (`sentinel_postgres`) to pass its health check and starts on port `8000`.

On first start the knowledge base is empty, so the app seeds it automatically: 20 verified INEC rules and 20 multilingual voter-FAQ entries (40 facts, with all 5 language columns indexed) with embeddings. The log line `[Startup] Knowledge base was empty; seeded verified INEC facts.` confirms it. To refresh the facts after editing `data/seeds/inec_verified_facts.json`, re-run the seeder; it upserts and is safe to repeat:

```bash
docker compose exec -T -e PYTHONPATH=/app api python scripts/seed_db.py
```

Open **http://localhost:8000**, open **Demo Controls ▾** in the top-right header, and click **Test Platform (Sample Rumors)** (enter the demo key when prompted). Seven multilingual rumors are ingested, clustered, and queued for review.

| URL | What it is |
|---|---|
| http://localhost:8000 | Sently AI Observer Console (3-tab workspace) |
| http://localhost:8000/docs | Swagger UI |
| http://localhost:8000/api/v1/health | Health check: database, pgvector, embedding backend, and signing key status |

The demo observer/reviewer key is `sentinel-observer-2026`. Enter it once when saving a verdict, signing an official statement, or running/resetting demo controls; the browser remembers it for that tab session (`sently_reviewer_key`).

To clear demo claims and start over, open **Demo Controls ▾ → Reset & Start Fresh** (or `POST /api/v1/simulate/reset`). Verified facts are preserved.

## Running without Docker

You need Python 3.11+ and a PostgreSQL 16 server with the `pgvector` extension available (`CREATE EXTENSION vector` is run for you on startup, but the extension must be installed on the server).

```bash
cp .env.example .env            # edit DATABASE_URL to point at your PostgreSQL
python -m venv venv
source venv/bin/activate        # Windows: .\venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

The knowledge base seeds itself on first start (and refreshes stale FAQ embeddings idempotently). Outside Docker the embedding model is downloaded from Hugging Face on first use, so the first run needs internet access. To re-seed later run `PYTHONPATH=. python scripts/seed_db.py` (Windows PowerShell: `$env:PYTHONPATH="."` first).

## Using the observer console

The console at `/` is organized into a 3-tab role-separated workspace with no build step or external dependencies:

**Metrics row** — reports checked, pending review, trending narratives, urgent alerts. Counts come from `GET /api/v1/claims/stats`.

1. **Tab 1 — `1. Triage Queue (Analyst)`:**
   - **Trending Narratives** on the left (click any card to filter the queue to that narrative).
   - **Reports Queue** on the right with sort dropdown (`Riskiest first` / `Most recent`), status dropdown (`All`, `Needs review`, `Being Checked`, `False Rumor`, `Misleading`, `Verified`, `Not Sure Yet`), server-side **Language Filter Pills** (`All Languages`, `English`, `Nigerian Pidgin`, `Hausa`, `Yoruba`, `Igbo`), and severity-accented cards.
   - **Review & Decide** opens a slide-over drawer showing plain-English rationale, AI confidence & abstention threshold, risk & spread scores, matched INEC rules, 5-language ready-to-share replies with copy buttons, **Use Suggested Reason**, the decision form (`False Rumor (Debunked)`, `Misleading / Half-Truth`, `Confirmed True`, `Not Sure Yet`), and review audit history (with reviewer role and timestamps).
2. **Tab 2 — `2. Check a Rumor / Media (Observer)`:**
   - Unified **Submit Rumor for Check** card with a **Text Claim** / **Image or Flyer** toggle (including 5-language sample chips).
   - Text submissions display `should_abstain` / `confidence_score` status and matched INEC rules immediately, provide a **Copy Status Link** (`?claim=ID`), and track submissions in **My Recent Checks** (`localStorage`) with a live `Verdict Ready` badge and read-only **Fact-Check Verdict** drawer once reviewed.
   - Image/flyer submissions run Track 1D + 1C screening and render `automated_cues`, `perceptual_hash` (`dhash`), `sha256_prefix`, `ai_markers`, `ela_summary`, `has_gps_metadata`, `exif_summary`, optional vision cues, and the verification checklist.
3. **Tab 3 — `3. INEC Fact Base & Provenance`:**
   - **Search Official INEC Facts** (`BVAS`, `IReV`, `2:30 PM`, `PVC`) powered by `pgvector` with stopword-safe keyword fallback.
   - **Verify an Official Statement** (Track 1C Provenance) with three mode toggles: **Verify Statement** (with one-click sample statement & seal tamper test), **Verify File & Seal** (`POST /api/v1/provenance/verify-file`), and **Sign Official Statement** (`POST /api/v1/provenance/sign`, requiring `X-Reviewer-Key`).

## What the pipeline returns

Real outputs from the running system against the seeded knowledge base. Risk is computed from the text; priority also factors in spread and attached media.

**Pidgin, matched** — `Dem say BVAS don spoil for PU 014 Eti-Osa, make una go house!`

| Field | Value |
|---|---|
| Language | `pcm` |
| Risk score | 0.85 |
| Matched rule | BVAS Accreditation (similarity 0.62) |
| Source | Electoral Act 2022, Section 47(2)-(3) / INEC Regulations & Guidelines |
| Confidence | 0.70, flagged for review |

**English, matched** — `IReV portal is down so polling unit Form EC8A results are invalid.`

| Field | Value |
|---|---|
| Language | `en` |
| Risk score | 0.60 |
| Matched rule | Result Transmission & IReV (similarity 0.50) |
| Source | INEC Public Clarification on IReV & Electoral Act 2022, Section 60 |
| Confidence | 0.53, flagged for review |

**Hausa, low-confidence match** — `Jami'an zabe sun rufe akwati tun karfe 2:30 duk da mutane suna layi.`

| Field | Value |
|---|---|
| Language | `ha` |
| Risk score | 0.85 |
| Matched rule | Voting Hours & Queue (similarity 0.29, retrieved cross-lingually) |
| Source | INEC Regulations and Guidelines for the Conduct of Elections |
| Confidence | 0.48, right at the abstention threshold; shown to the reviewer as a 48% match |

**English, abstained** — `I heard something is wrong with the new voting app`

| Field | Value |
|---|---|
| Language | `en` |
| Risk score | 0.20 |
| Nearest fact | Voter FAQ: Misinformation (similarity 0.57), but the claim names no concrete electoral mechanism |
| Confidence | 0.44, below the 0.48 abstention threshold |
| Outcome | Queued with "No closely matching official INEC rule found. This claim requires manual verification by an accredited observer." |

The last case is deliberate: when the signal is weak the system says so and hands the claim to a human rather than guessing. Confidence combines rule similarity (65%) and risk score (35%), so a vague, low-risk claim abstains even when a loosely related FAQ entry exists.

## How it works

```
Ingest -> Scrub PII (raw_text & cleaned_text) -> Detect language -> Embed (384-d ONNX)
   -> Cluster (pgvector cosine, threshold 0.52, row-locked)
   -> Match INEC rules (vector RAG, min_similarity 0.25 + keyword fallback)
   -> Score risk and triage priority (bidirectional patterns)
   -> Explain (rationale, confidence, abstain < 0.48 or offline -> 0.0)
   -> pending_human_review -> Observer verdict -> Immutable Audit log
```

**Services** (`app/services/`)

| Module | Role |
|---|---|
| `nlp/multilingual.py` | Zero-width stripping, Cyrillic homoglyph normalization, acronym de-obfuscation, Nigerian-language lexicons, language detection, pre-storage `scrub_pii`, bidirectional risk and priority scoring |
| `embeddings.py` | Thread-safe FastEmbed ONNX embeddings (`paraphrase-multilingual-MiniLM-L12-v2`, L2-normalised) with `asyncio.to_thread` offloading and `EMBEDDING_THREADS` |
| `clustering.py` | Row-locked (`with_for_update()`) assignment to the nearest narrative centroid or creation of a new cluster; clean offline bucket when semantic model is unavailable |
| `rag.py` | Cosine search over `verified_facts` (`min_similarity = 0.25`) with stopword-filtered keyword fallback |
| `explainer.py` | Rationale, confidence, abstention, 5-language reply drafts; optional Azure OpenAI (`gpt-4o-mini`) or Gemini 2.0 Flash (`x-goog-api-key` header) skipped on abstention |
| `knowledge_base.py` | Loads and upserts the 20 INEC rules and 20 5-language voter FAQs; seeds automatically on an empty database and refreshes stale FAQ embeddings |
| `media_screening.py` | Pillow `25M`-pixel decompression-bomb guard, canonical MIME, `dhash`, PNG/XMP/C2PA AI markers, downsampled `1024x1024` ELA cues, `has_gps_metadata`, optional Azure OpenAI / Gemini Vision |
| `provenance.py` | SHA-256 + HMAC-SHA256 `sently-c2pa-lite/1.0` content manifests (Track 1C), verifying both `sently.*` and legacy `sentinel.*` seals |

**Data model** (PostgreSQL 16 + pgvector)

| Table | Contents |
|---|---|
| `claims` | Scrubbed `raw_text` and `cleaned_text`, language, risk and spread scores, triage priority, 384-d embedding, status |
| `narratives` | Cluster centroid embedding, volume, velocity, threat level |
| `verified_facts` | INEC rules and 5-language FAQ entries with embeddings and source citations |
| `human_reviews` | Append-only audit of reviewer verdicts with state transitions |

**Stack:** Python 3.11, FastAPI, SQLAlchemy 2 (asyncpg), PostgreSQL 16 + pgvector, FastEmbed (ONNX), Pillow, slowapi, Azure Container Apps (`sentinel-ai-app`, `0.5 CPU / 1 Gi`), Neon PostgreSQL 16, Docker Compose. Frontend is vanilla HTML/CSS/JS.

## API

Base path `/api/v1`. Interactive docs at `/docs`. Full contract in [docs/API_REFERENCE.md](docs/API_REFERENCE.md).

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | Service, database, pgvector, embedding backend, and signing key status |
| GET | `/info` | Project metadata and links |
| POST | `/claims/` | Ingest a claim; returns triage, cluster, matched facts, and explanation |
| GET | `/claims/` | List claims (`status`, `cluster_id`, `language`, `search`, `sort_by`, `limit`, `offset`) |
| GET | `/claims/stats` | Dashboard counts |
| GET | `/claims/{claim_id}` | One claim with verification details |
| POST | `/claims/screen-media` | Screen an uploaded image (`<= 5 MB`); returns metadata (`dhash`, AI markers, ELA, GPS check), checklist, and provenance manifest |
| GET | `/narratives/` | Trending narrative clusters |
| POST | `/narratives/` | Create a narrative cluster with centroid embedding (requires `X-Reviewer-Key`) |
| GET | `/narratives/{narrative_id}` | One narrative |
| GET | `/facts/` | List verified facts |
| POST | `/facts/` | Create a verified fact with embedding (requires `X-Reviewer-Key`) |
| POST | `/facts/search` | Vector search over verified facts (`query_text`, `top_k`, `topic_filter`) |
| POST | `/reviews/` | Record a reviewer verdict (requires `X-Reviewer-Key`) |
| GET | `/reviews/claim/{claim_id}` | Review history for a claim |
| POST | `/provenance/sign` | Issue a signed content manifest for an official statement (requires `X-Reviewer-Key`) |
| POST | `/provenance/verify` | Verify a text manifest |
| POST | `/provenance/verify-file` | Verify an uploaded file (`<= 5 MB`) against a manifest |
| POST | `/simulate/run` | Load the seven-claim demo feed (idempotent) |
| POST | `/simulate/reset` | Delete demo claims and clusters; keeps facts |

**Authentication.** `POST /reviews/`, `POST /provenance/sign`, `POST /facts/`, and `POST /narratives/` require the `X-Reviewer-Key` header. It accepts the shared `REVIEWER_API_KEY` or any per-reviewer token from `REVIEWER_TOKENS`; the resolved identity is bound to the audit record. When `ENVIRONMENT=production` and both `REVIEWER_API_KEY` and `REVIEWER_TOKENS` are empty, authenticated endpoints fail closed with `503`.

**Rate limits.** Ingestion, media screening, provenance signing/file verify, fact creation, and narrative creation: `20/minute` (`RATE_LIMIT_INGEST`). Search, text verify, and review: `60/minute` (`RATE_LIMIT_DEFAULT`). Exceeding a limit returns a structured `429`.

## Configuration

Copy `.env.example` to `.env`. Docker Compose reads `.env` for the variables it references and supplies working defaults otherwise.

| Variable | Default | Notes |
|---|---|---|
| `PROJECT_NAME` | `Sently AI` | Application display name |
| `ENVIRONMENT` | `development` | Set `production` to enforce fail-closed RBAC (`503` if keys unset) |
| `DATABASE_URL` | `postgresql+asyncpg://sentinel:sentinel_secure_pass@localhost:5432/sentinel_db` | Compose overrides the host to `db`; Neon SSL handled automatically |
| `REVIEWER_API_KEY` | `sentinel-observer-2026` | Shared reviewer key; change it outside demos |
| `REVIEWER_TOKENS` | empty | Per-reviewer tokens, `token:role:name` entries or JSON object |
| `RATE_LIMIT_DEFAULT` | `60/minute` | Search, text verify, review |
| `RATE_LIMIT_INGEST` | `20/minute` | Claim ingestion, media screening, sign, fact/narrative creation |
| `EMBEDDING_MODEL_NAME` | `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` | 384-d; changing the model requires re-seeding |
| `EMBEDDING_THREADS` | empty | Optional ONNX Runtime thread cap for `0.5 CPU` containers |
| `AZURE_OPENAI_ENDPOINT` | empty | Optional primary LLM endpoint (`gpt-4o-mini` rationale & vision) |
| `AZURE_OPENAI_API_KEY` | empty | Optional Azure OpenAI key |
| `AZURE_OPENAI_DEPLOYMENT` | `gpt-4o-mini` | Azure OpenAI deployment name |
| `AZURE_OPENAI_API_VERSION` | `2024-10-21` | Azure OpenAI API version |
| `GEMINI_API_KEY` | empty | Optional fallback LLM/Vision key (sent via `x-goog-api-key` header) |
| `ALLOWED_ORIGINS` | `["http://localhost:3000","http://localhost:8000"]` | CORS |
| `SECRET_KEY` | placeholder | Set a real value outside demos for Track 1C HMAC signing |

## Tests and evaluation

```bash
docker compose exec -T -e PYTHONPATH=/app api pytest tests/ -v
docker compose exec -T -e PYTHONPATH=/app api python scripts/evaluate.py
```

(Or locally with `PYTHONPATH=. pytest tests/ -v` and `PYTHONPATH=. python scripts/evaluate.py`.)

Neither needs a live database. The pytest suite (`25+` unit, security, provenance, media-screening, and benchmark tests across `tests/test_knowledge_base.py`, `tests/test_nlp.py`, and `tests/test_platform_features.py`) passes cleanly. `evaluate.py` runs the 300-claim official synthetic set plus the 30-claim Hausa/Yoruba/Igbo set, achieving **1.000 Combined F1** across all 5 languages, **55/55 (100.0%)** abstention on `unverifiable` claims, **98.7%** cluster compression (`4` clusters), and **14.20 ms/claim** average latency. Full numbers are recorded in [docs/EVALUATION_REPORT.md](docs/EVALUATION_REPORT.md). GitHub Actions (`Sently AI CI`) runs both on every push and pull request.

## Project structure

```
app/
  main.py                 FastAPI app, lifespan, CSP/OWASP headers, static console
  api/v1/endpoints/       health, claims, narratives, facts, reviews, provenance, simulate
  core/                   config, database, security (RBAC, keys), proxy-aware limiter
  models/  schemas/       SQLAlchemy models and Pydantic schemas
  services/               embeddings, clustering, rag, explainer, media_screening, provenance, knowledge_base, nlp/
  static/                 index.html (3-tab observer console), sently-logo.svg, favicon.svg
data/
  seeds/                  inec_verified_facts.json (20 rules)
  official/               synthetic claim set (300) and multilingual voter FAQ (20)
  test/                   Hausa/Yoruba/Igbo test claims (30)
docs/                     architecture, API reference, evaluation, model card, datasheet, pitch deck
scripts/                  seed_db.py, evaluate.py
tests/                    pytest suites
branding/                 Sently AI logo SVGs and brand guide
```

## Security and responsible AI

- **No autonomous declarations.** The system never declares a winner, never labels a claim or image as true or fake on its own, and abstains below `0.48` confidence (or `0.0` when the semantic model is offline).
- **NDPA 2023.** Zero-width characters are stripped first, and URLs, emails, `@handles`, phone numbers (`+234` and formatted variants), and 11-digit identifiers are removed from both `raw_text` and `cleaned_text` before persistence; reporter tags containing emails, digits, or handles are hashed with `blake2b`. Raw EXIF GPS coordinates are never surfaced.
- **Explainability.** Every flag carries the matched rule, its citation, a similarity score, a confidence score, and a plain-language rationale.
- **Auditability.** Reviewer verdicts are append-only, bound to a verified reviewer identity, and record state transitions.
- **Isolation.** No connection to live BVAS, IReV, or the voter register. Inputs are public posts or synthetic data.
- **Hardening.** Proxy-aware rate limits, CSP & OWASP security headers, strict Pydantic bounds, Pillow `25M`-pixel bomb checks, `5 MB` streaming upload caps, and HMAC-signed provenance manifests.

See [docs/SAFETY_AND_LIMITATIONS.md](docs/SAFETY_AND_LIMITATIONS.md) for known failure modes.

## Documentation

| Document | Purpose |
|---|---|
| [DEMO.md](DEMO.md) | Step-by-step walkthrough of the 3-tab console |
| [SUBMISSION.md](SUBMISSION.md) | Hackathon submission brief |
| [docs/Sentinel-AI-Pitch.pptx](docs/Sentinel-AI-Pitch.pptx) | Ten-slide pitch deck with speaker notes |
| [docs/PROBLEM_STATEMENT.md](docs/PROBLEM_STATEMENT.md) | Problem framing |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | System design, Azure Container Apps footprint, and storage boundaries |
| [docs/API_REFERENCE.md](docs/API_REFERENCE.md) | Endpoint contracts and rate limits |
| [docs/METHODOLOGY.md](docs/METHODOLOGY.md) | How the pipeline was designed and tuned |
| [docs/EVALUATION_REPORT.md](docs/EVALUATION_REPORT.md) | Benchmark results |
| [docs/MODEL_CARD.md](docs/MODEL_CARD.md) | Embedding model and scoring card |
| [docs/DATASHEET.md](docs/DATASHEET.md) | Datasets used |
| [docs/SAFETY_AND_LIMITATIONS.md](docs/SAFETY_AND_LIMITATIONS.md) | Guardrails and limitations |
| [branding/BRAND_GUIDE.md](branding/BRAND_GUIDE.md) | Logo files and colours |

## Troubleshooting

**The header pill says "Degraded: semantic model not loaded", or `/api/v1/health` reports `status: degraded`.** The embedding model failed to load and the app refuses to generate hash vectors or match rules, routing every claim to manual review (`confidence_score = 0.0`, `should_abstain = true`) until fixed. The usual cause is an old `.env` that still sets `EMBEDDING_MODEL_NAME=sentence-transformers/all-MiniLM-L6-v2`: the Docker image runs offline and only contains `paraphrase-multilingual-MiniLM-L12-v2`, so any other name cannot load. Remove or update that line and restart `sentinel_api`.

**Every claim says "No closely matching official INEC rule found."** The knowledge base is empty. It seeds itself on first start; if `GET /api/v1/facts/` returns no rows, check `docker compose logs api` for a `[Warning]` during startup (usually the database was not ready) and restart the API container or run the seed command from Quick start.

**`ModuleNotFoundError: No module named 'app'` when seeding.** Set `PYTHONPATH` to the repo root (`/app` inside the container, `.` locally).

**Port 8000 already in use.** Change the host port in `docker-compose.yml` (`"8000:8000"` to `"8080:8000"`) and open that port instead.

**API container restarts or health shows database unhealthy.** PostgreSQL may still be initialising; wait for `docker compose ps` to show `sentinel_postgres` healthy, then `docker compose logs api`.

**Media screening says metadata only.** Vision AI is optional. Set `AZURE_OPENAI_ENDPOINT` + `AZURE_OPENAI_API_KEY` (or `GEMINI_API_KEY`) in `.env` and restart the API container to enable OCR and visual cues. Deterministic Track 1D forensics (`dhash`, PNG/XMP AI markers, downsampled ELA, GPS check) always run locally.

**Changed `EMBEDDING_MODEL_NAME`.** Re-run `scripts/seed_db.py` so stored fact embeddings match the new model, and reset demo claims.

## Team and license

Sently AI Labs: Victor Okpe (backend and systems), Jezreal Momoh (AI and software engineering), Joy Umofia (product and design).

MIT License (code) and CC BY 4.0 (documentation and synthetic datasets) — see [LICENSE](LICENSE). Built for the #AI4Elections Hackathon hosted by Rise Networks with INEC and partners. Electoral Act 2022 and INEC regulations are the authoritative sources for the knowledge base.
