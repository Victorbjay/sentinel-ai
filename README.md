# Sentinel-AI

[![CI](https://github.com/Victorbjay/sentinel-ai/actions/workflows/ci.yml/badge.svg)](https://github.com/Victorbjay/sentinel-ai/actions/workflows/ci.yml)

**Real-time election rumor intelligence for accredited observers.**
Built for the #AI4Elections Hackathon, Track 1: AI and Trustworthy Electoral Information.

Sentinel-AI ingests election-related posts in English, Nigerian Pidgin, Hausa, Yoruba and Igbo, clusters them into narratives, cross-references each one against Electoral Act 2022 and INEC regulations using vector search, and places the result in a review queue. The AI triages; an accredited observer makes every verdict, and every verdict is written to an immutable audit trail.

**Highlights**

- Five Nigerian languages in one pipeline, with multilingual embeddings (`paraphrase-multilingual-MiniLM-L12-v2`, 384-d, ONNX, runs offline)
- Semantic narrative clustering with `pgvector`: 300 synthetic claims collapse into 4 narratives
- Vector RAG against a 20-rule INEC knowledge base, each rule cited by section
- Confidence-based abstention: 55/55 unverifiable claims deferred to a human
- Track 1C content provenance (SHA-256 + HMAC manifests) and Track 1D media screening
- NDPA 2023 scrubbing before storage, per-reviewer RBAC, rate limiting, security headers
- Low-bandwidth observer console in plain HTML/CSS/JS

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

The first build takes a few minutes: it installs dependencies and downloads the multilingual embedding model into the image, so the running container never needs network access. The API container then waits for PostgreSQL to pass its health check and starts on port 8000.

On first start the knowledge base is empty, so the app seeds it automatically: 20 verified INEC rules and 20 multilingual voter-FAQ entries (40 facts) with embeddings. The log line `[Startup] Knowledge base was empty; seeded verified INEC facts.` confirms it. To refresh the facts after editing `data/seeds/inec_verified_facts.json`, re-run the seeder; it upserts and is safe to repeat:

```bash
docker compose exec -e PYTHONPATH=/app api python scripts/seed_db.py
```

Open **http://localhost:8000**, open **Demo Controls ▾** in the top-right header, and click **Test Platform (Sample Rumors)** (enter the demo key when prompted). Seven multilingual rumors are ingested, clustered and queued for review.

| URL | What it is |
|---|---|
| http://localhost:8000 | Observer console (3-tab workspace) |
| http://localhost:8000/docs | Swagger UI |
| http://localhost:8000/api/v1/health | Health check: database, pgvector, and which embedding backend is loaded |

The demo observer/reviewer key is `sentinel-observer-2026`. Enter it once when saving a verdict or running/resetting demo controls; the browser remembers it for that tab session.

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

The knowledge base seeds itself on first start. Outside Docker the embedding model is downloaded from Hugging Face on first use, so the first run needs internet access. To re-seed later run `PYTHONPATH=. python scripts/seed_db.py` (Windows PowerShell: `$env:PYTHONPATH="."` first).

## Using the observer console

The console at `/` is organized into a 3-tab role-separated workspace with no build step or external dependencies:

**Metrics row** — reports checked, pending review, trending narratives, urgent alerts. Counts come from `GET /api/v1/claims/stats`.

1. **Tab 1 — Triage Queue (Analyst):**
   - **Trending Narratives** on the left (click any card to filter the queue to that narrative).
   - **Reports Queue** on the right with status/sort dropdowns, **Language Filter Pills** (`All`, `English`, `Nigerian Pidgin`, `Hausa`, `Yoruba`, `Igbo`), and severity-accented cards.
   - **Review & Decide** opens a slide-over drawer showing plain-English rationale, matched INEC rules, 5-language ready-to-share replies with copy buttons, **Use Suggested Reason**, the decision form (`False Rumor`, `Misleading`, `Confirmed True`, `Not Sure Yet`), and review history.
2. **Tab 2 — Check a Rumor / Media (Observer):**
   - Unified **Submit Rumor for Check** card with a **Text Claim** / **Image or Flyer** toggle (including 5-language sample chips).
   - Shows the matched INEC rule in plain English immediately, provides a **Copy Status Link** (`?claim=ID`), and tracks submissions in **My Recent Checks** (`localStorage`) with a live `Verdict Ready` badge and read-only **Fact-Check Verdict** drawer once reviewed.
3. **Tab 3 — INEC Fact Base & Provenance:**
   - **Search Official INEC Facts** (`BVAS`, `IReV`, `2:30 PM`, `PVC`) and **Verify an Official Statement** (with a one-click sample statement & seal tamper check).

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
| Matched rule | Voting Hours & Queue (similarity 0.29, retrieved cross-lingually from an English-language rule) |
| Source | INEC Regulations and Guidelines for the Conduct of Elections |
| Confidence | 0.48, exactly at the abstention threshold; shown to the reviewer as a 48% match |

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
Ingest  ->  Scrub PII  ->  Detect language  ->  Embed (384-d)
   ->  Cluster (pgvector cosine, threshold 0.52)
   ->  Match INEC rules (vector RAG)
   ->  Score risk and triage priority
   ->  Explain (rationale, confidence, abstain below 0.48)
   ->  pending_human_review  ->  Observer verdict  ->  Audit log
```

**Services** (`app/services/`)

| Module | Role |
|---|---|
| `nlp/multilingual.py` | Normalisation, Nigerian-language lexicons, language detection, PII scrubbing, risk and priority scoring, acronym de-obfuscation |
| `embeddings.py` | FastEmbed ONNX embeddings, L2-normalised |
| `clustering.py` | Assigns each claim to the nearest narrative centroid or opens a new one |
| `rag.py` | Cosine search over `verified_facts` |
| `explainer.py` | Rationale, confidence, abstention, multilingual reply drafts; optional Gemini rationale |
| `knowledge_base.py` | Loads and upserts the INEC rules and voter FAQ; seeds automatically on an empty database |
| `media_screening.py` | Pillow validation, EXIF inspection, verification checklist; optional Gemini Vision |
| `provenance.py` | SHA-256 + HMAC-SHA256 content manifests (Track 1C) |

**Data model** (PostgreSQL 16 + pgvector)

| Table | Contents |
|---|---|
| `claims` | Redacted text, language, risk and spread scores, triage priority, 384-d embedding, status |
| `narratives` | Cluster centroid embedding, volume, velocity, threat level |
| `verified_facts` | INEC rules and FAQ entries with embeddings and source citations |
| `human_reviews` | Append-only audit of reviewer verdicts |

**Stack:** Python 3.11, FastAPI, SQLAlchemy 2 (asyncpg), PostgreSQL 16 + pgvector, FastEmbed, Pillow, slowapi, Docker Compose. Frontend is vanilla HTML/CSS/JS.

## API

Base path `/api/v1`. Interactive docs at `/docs`. Full contract in [docs/API_REFERENCE.md](docs/API_REFERENCE.md).

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | Service, database and pgvector status |
| GET | `/info` | Project metadata and links |
| POST | `/claims/` | Ingest a claim; returns triage, cluster, matched facts and explanation |
| GET | `/claims/` | List claims (`status`, `cluster_id`, `sort_by`, `limit`) |
| GET | `/claims/stats` | Dashboard counts |
| GET | `/claims/{claim_id}` | One claim with verification details |
| POST | `/claims/screen-media` | Screen an uploaded image; returns metadata, checklist and provenance manifest |
| GET | `/narratives/` | Trending narrative clusters |
| GET | `/narratives/{narrative_id}` | One narrative |
| GET | `/facts/` | List verified facts |
| POST | `/facts/search` | Vector search over verified facts (`query_text`, `top_k`) |
| POST | `/reviews/` | Record a reviewer verdict (requires `X-Reviewer-Key`) |
| GET | `/reviews/claim/{claim_id}` | Review history for a claim |
| POST | `/provenance/sign` | Issue a content manifest for a payload |
| POST | `/provenance/verify` | Verify a manifest |
| POST | `/provenance/verify-file` | Verify an uploaded file against a manifest |
| POST | `/simulate/run` | Load the seven-claim demo feed (idempotent) |
| POST | `/simulate/reset` | Delete demo claims and clusters; keeps facts |

**Authentication.** `POST /reviews/` requires the `X-Reviewer-Key` header. It accepts the shared `REVIEWER_API_KEY` or any per-reviewer token from `REVIEWER_TOKENS`; the resolved identity is bound to the audit record.

**Rate limits.** Ingestion and media screening: 20 requests/minute. Search, verify and review: 60 requests/minute. Exceeding a limit returns a structured `429`.

## Configuration

Copy `.env.example` to `.env`. Docker Compose reads `.env` for the variables it references and supplies working defaults otherwise.

| Variable | Default | Notes |
|---|---|---|
| `DATABASE_URL` | `postgresql+asyncpg://sentinel:sentinel_secure_pass@localhost:5432/sentinel_db` | Compose overrides the host to `db` |
| `REVIEWER_API_KEY` | `sentinel-observer-2026` | Shared reviewer key; change it outside demos |
| `REVIEWER_TOKENS` | empty | Per-reviewer tokens, `token:role:name` entries separated by commas |
| `RATE_LIMIT_DEFAULT` | `60/minute` | Search, verify, review |
| `RATE_LIMIT_INGEST` | `20/minute` | Claim ingestion and media screening |
| `EMBEDDING_MODEL_NAME` | `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` | 384-d; changing the model requires re-seeding |
| `GEMINI_API_KEY` | empty | Optional. Enables Gemini rationale and Gemini Vision in media screening |
| `ALLOWED_ORIGINS` | `["http://localhost:3000","http://localhost:8000"]` | CORS |
| `SECRET_KEY` | placeholder | Set a real value outside demos |

## Tests and evaluation

```bash
PYTHONPATH=. pytest tests/ -v          # 23 tests: NLP rules, platform features, seed data
PYTHONPATH=. python scripts/evaluate.py
```

Neither needs a database. `evaluate.py` runs the 300-claim official synthetic set plus the 30-claim Hausa/Yoruba/Igbo set, compares against a 5-fold TF-IDF baseline, and reports per-language precision/recall/F1, cluster compression, abstention rate, cross-lingual similarity and adversarial consistency. Results are recorded in [docs/EVALUATION_REPORT.md](docs/EVALUATION_REPORT.md). GitHub Actions runs both on every push and pull request.

## Project structure

```
app/
  main.py                 FastAPI app, lifespan, static console
  api/v1/endpoints/       health, claims, narratives, facts, reviews, provenance, simulate
  core/                   config, database, security (RBAC, headers), limiter
  models/  schemas/       SQLAlchemy models and Pydantic schemas
  services/               embeddings, clustering, rag, explainer, media_screening, provenance, knowledge_base, nlp/
  static/                 index.html (observer console), logo, favicon
data/
  seeds/                  inec_verified_facts.json (20 rules)
  official/               synthetic claim set (300) and multilingual voter FAQ
  test/                   Hausa/Yoruba/Igbo test claims (30)
docs/                     architecture, API reference, evaluation, model card, datasheet, pitch deck
scripts/                  seed_db.py, evaluate.py
tests/                    pytest suites
branding/                 logo SVGs and brand guide
```

## Security and responsible AI

- **No autonomous declarations.** The system never declares a winner, never labels a claim or image as true or fake on its own, and abstains below a confidence threshold.
- **NDPA 2023.** URLs, emails, `@handles`, phone numbers and 11-digit identifiers are removed before persistence; reporter tags containing emails or digits are hashed with blake2b.
- **Explainability.** Every flag carries the matched rule, its citation, a similarity score, a confidence score and a plain-language rationale.
- **Auditability.** Reviewer verdicts are append-only and bound to a verified reviewer identity.
- **Isolation.** No connection to BVAS, IReV or the voter register. Inputs are public posts or synthetic data.
- **Hardening.** Per-endpoint rate limits, OWASP security headers, strict Pydantic bounds, Pillow image validation, HMAC-signed provenance manifests.

See [docs/SAFETY_AND_LIMITATIONS.md](docs/SAFETY_AND_LIMITATIONS.md) for known failure modes.

## Documentation

| Document | Purpose |
|---|---|
| [DEMO.md](DEMO.md) | Step-by-step walkthrough of the console |
| [SUBMISSION.md](SUBMISSION.md) | Hackathon submission brief |
| [docs/Sentinel-AI-Pitch.pptx](docs/Sentinel-AI-Pitch.pptx) | Ten-slide pitch deck with speaker notes |
| [docs/PROBLEM_STATEMENT.md](docs/PROBLEM_STATEMENT.md) | Problem framing |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | System design and storage boundaries |
| [docs/API_REFERENCE.md](docs/API_REFERENCE.md) | Endpoint contracts and rate limits |
| [docs/METHODOLOGY.md](docs/METHODOLOGY.md) | How the pipeline was designed and tuned |
| [docs/EVALUATION_REPORT.md](docs/EVALUATION_REPORT.md) | Benchmark results |
| [docs/MODEL_CARD.md](docs/MODEL_CARD.md) | Embedding model and scoring card |
| [docs/DATASHEET.md](docs/DATASHEET.md) | Datasets used |
| [docs/SAFETY_AND_LIMITATIONS.md](docs/SAFETY_AND_LIMITATIONS.md) | Guardrails and limitations |
| [branding/BRAND_GUIDE.md](branding/BRAND_GUIDE.md) | Logo files and colours |

## Troubleshooting

**The header pill says "Degraded: semantic model not loaded", or `/api/v1/health` reports `status: degraded`.** The embedding model failed to load and the app is using a meaningless hash fallback; it refuses to match rules and routes every claim to manual review until fixed. The usual cause is an old `.env` that still sets `EMBEDDING_MODEL_NAME=sentence-transformers/all-MiniLM-L6-v2`: the Docker image runs offline and only contains the multilingual model, so any other name cannot load. Remove or update that line (the default is correct) and restart the API container. If the name is right, rebuild with `docker compose build --no-cache api` and read the build log. Outside Docker, check internet access to Hugging Face on first run.

**Every claim says "No closely matching official INEC rule found."** The knowledge base is empty. It seeds itself on first start; if `GET /api/v1/facts/` returns no rows, check `docker compose logs api` for a `[Warning]` during startup (usually the database was not ready) and restart the API container or run the seed command from Quick start.

**`ModuleNotFoundError: No module named 'app'` when seeding.** Set `PYTHONPATH` to the repo root (`/app` inside the container, `.` locally).

**Port 8000 already in use.** Change the host port in `docker-compose.yml` (`"8000:8000"` to `"8080:8000"`) and open that port instead.

**API container restarts or health shows database unhealthy.** PostgreSQL may still be initialising; wait for `docker compose ps` to show `sentinel_postgres` healthy, then `docker compose logs api`.

**Media screening says metadata only.** Gemini Vision is optional. Set `GEMINI_API_KEY` in `.env` and restart the API container to enable OCR and visual cues.

**Changed `EMBEDDING_MODEL_NAME`.** Re-run `scripts/seed_db.py` so stored fact embeddings match the new model, and reset demo claims.

## Team and license

Sentinel AI Labs: Victor Okpe (backend and systems), Jezreal Momoh (AI and software engineering), Joy Umofia (product and design).

Apache 2.0. Built for the #AI4Elections Hackathon hosted by Rise Networks with INEC and partners. Electoral Act 2022 and INEC regulations are the authoritative sources for the knowledge base.
