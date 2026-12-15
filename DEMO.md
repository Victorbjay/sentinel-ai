# Sently AI Demo Guide

## Quick Start (2 minutes)

### 1. Start the Platform
```bash
docker compose up -d --build
```

The system will be ready at **http://localhost:8000**. On first start it seeds the INEC knowledge base (40 verified facts: 20 Electoral Act 2022 rules + 20 5-language voter FAQs) automatically.

### 2. Load Sample Data
Once the page loads, open **Demo Controls ▾** in the top-right header and click **"Test Platform (Sample Rumors)"** (enter demo key `sentinel-observer-2026` when prompted) to ingest 7 multilingual election-related rumors.

### 3. Explore the Dashboard

#### **Key Metrics (top)**
- **Reports Checked:** Total claims processed
- **Pending Review:** Reports awaiting accredited fact-checker decisions
- **Trending Narratives:** Clustered discussion themes detected via `pgvector`
- **Urgent Alerts:** High-threat narratives flagged for priority review

---

## 3-Tab Observer Console Tour

### **Tab 1 — `1. Triage Queue (Analyst)`**

#### Trending Narratives (Left Panel)
- Real-time semantic clusters of similar election rumors across languages
- Shows threat level (`critical` / `high` / `medium` / `low`), volume, and velocity (`/hr`)
- Click any narrative card to filter the Reports Queue to that cluster

#### Reports Queue (Right Panel)
- **Sort By:** Riskiest first (default) or Most recent
- **Status Filter:** All, Needs review, Being Checked, False Rumor, Misleading, Verified, Not Sure Yet
- **Language Filter Pills:** Server-side filtering across `All Languages`, `English`, `Nigerian Pidgin`, `Hausa`, `Yoruba`, and `Igbo`
- Click **"Review & Decide"** on any card to open the slide-over Review Drawer:
  1. **What was reported:** Scrubbed post text (PII removed before storage)
  2. **AI Analysis:** Plain-English rationale, **confidence score**, **abstention threshold** (`0.48`), **risk score**, and **spread score**
  3. **Official INEC Rules Found:** Matched regulations, similarity score, and authoritative source citations
  4. **Ready-to-Share Replies:** Copy-paste fact-check drafts in all 5 languages (`en`, `pcm`, `ha`, `yo`, `ig`)
  5. **Save Your Decision:** Enter reviewer name, choose verdict (`False Rumor (Debunked)`, `Misleading / Half-Truth`, `Confirmed True`, `Not Sure Yet`), enter `X-Reviewer-Key` (`sentinel-observer-2026` in demo mode), and submit an immutable audit entry (displaying `reviewer_role` and timestamp in review history)

---

### **Tab 2 — `2. Check a Rumor / Media (Observer)`**

#### Mode 1: Text Claim
- Paste any election-related text (WhatsApp, X, Facebook, Telegram, News) or click one of the 5-language sample chips
- **What happens:**
  - PII (URLs, emails, `@handles`, `+234`/formatted phone numbers, 11-digit NINs) is scrubbed before storage
  - Zero-width characters and Cyrillic homoglyphs are normalized; language is detected (`en`, `pcm`, `ha`, `yo`, `ig`)
  - 384-d semantic embedding generated locally (`paraphrase-multilingual-MiniLM-L12-v2`)
  - Matched against INEC official rules (`pgvector`, `min_similarity = 0.25`) and clustered into narratives
  - Immediately displays `should_abstain` and `confidence_score`, matched rule, **Copy Status Link** (`?claim=ID`), and **My Recent Checks** status tracking

#### Mode 2: Image or Flyer (Track 1D + 1C)
- Upload a screenshot or election flyer (`<= 5 MB`, `25M`-pixel decompression-bomb limit)
- Inspects canonical image format/dimensions, `sha256_prefix`, 64-bit `perceptual_hash` (`dhash`), EXIF summary (`has_gps_metadata` privacy check without exposing coordinates), PNG/XMP/C2PA `ai_markers`, downsampled `1024x1024` advisory `ela_summary`, `automated_cues`, optional Azure OpenAI / Gemini Vision summary, Track 1C provenance manifest, and guided human verification checklist (never auto-labels fake or real)

---

### **Tab 3 — `3. INEC Fact Base & Provenance`**

#### Search Official INEC Facts (Left Panel)
- Query the 40-entry vector-embedded INEC rules and 5-language FAQ database (e.g., `"BVAS"`, `"IReV"`, `"2:30 PM"`, `"PVC"`)
- Automatically falls back to stopword-filtered keyword search if the semantic model is offline

#### Verify an Official Statement (Right Panel — Track 1C)
Switch between three Track 1C provenance workflows:
1. **Verify Statement:** Click **"Try with Sample Official Statement"** and run **"Check Authenticity"** (edit 1 word in the statement to observe `"tampered_content"` detection; supports both `sently.*` and legacy `sentinel.*` seals)
2. **Verify File & Seal:** Upload a file (`<= 5 MB`) and paste its JSON provenance manifest (`POST /api/v1/provenance/verify-file`)
3. **Sign Official Statement:** Enter an official advisory + publisher and sign it with `X-Reviewer-Key` (`POST /api/v1/provenance/sign`) to generate a tamper-evident `sently-c2pa-lite/1.0` HMAC-SHA256 seal

---

## Technical Architecture & Stack

### Data Flow
```
Claim Ingestion -> Pre-Storage PII Scrubbing (raw_text & cleaned_text)
    -> Multilingual Normalization & Language Detection (en, pcm, ha, yo, ig)
    -> Thread-Safe ONNX Embedding (FastEmbed paraphrase-multilingual-MiniLM-L12-v2, 384-d)
    -> Row-Locked Narrative Clustering (pgvector cosine @ 0.52 threshold)
    -> Vector RAG Search (40 INEC rules & 5-lang FAQs, min_similarity 0.25 + keyword fallback)
    -> Risk Scoring + Explainability (abstention < 0.48 or offline -> 0.0)
    -> Human-in-the-Loop Review Gate (pending_human_review) -> Immutable Audit Log
```

### Technology Stack
- **Backend:** FastAPI (Python 3.11+)
- **Database:** PostgreSQL 16 + `pgvector` extension (local Docker `sentinel_postgres` / Neon in production)
- **Embeddings:** FastEmbed ONNX (`sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`, 384-d)
- **NLP:** Multilingual normalization, zero-width & homoglyph defense, pre-storage `scrub_pii`, bidirectional risk scoring
- **Frontend:** Vanilla HTML/CSS/JS (zero build step, low-bandwidth)
- **Containerization:** Docker + Docker Compose (`sentinel_api`, `sentinel_postgres`) & Azure Container Apps (`sentinel-ai-app`, `0.5 CPU / 1 Gi`)
- **LLM Integration (Optional):** Azure OpenAI (`gpt-4o-mini`) or Gemini 2.0 Flash for grounded rationale and Vision OCR, with deterministic fallback

---

## Example Scenarios

These are real outputs from the running system with the knowledge base seeded.

### Scenario 1: BVAS Machine Rumor
**Input:** `"Dem say BVAS don spoil for PU 014 Eti-Osa, make una go house!"`
- **Detected Language:** Pidgin (`pcm`)
- **Risk Score:** 85%
- **Matched Rule:** "BVAS Accreditation" at 62% similarity — Electoral Act 2022, Section 47(2)-(3)
- **AI Confidence:** 70% — flagged for review
- **Suggested Reply:** 5-language fact-check drafts quoting the rule and its source

### Scenario 2: IReV Portal Rumor
**Input:** `"IReV portal is down so polling unit Form EC8A results are invalid."`
- **Detected Language:** English (`en`)
- **Risk Score:** 60%
- **Matched Rule:** "Result Transmission & IReV" at 50% similarity — Electoral Act 2022, Section 60
- **AI Confidence:** 53% — flagged for review
- **What the rule says:** IReV is a public viewing portal; the legally binding result is the physical Form EC8A signed at the polling unit

### Scenario 3: Queue Cutoff Claim (cross-lingual, low confidence)
**Input:** `"Jami'an zabe sun rufe akwati tun karfe 2:30 duk da mutane suna layi."`
- **Detected Language:** Hausa (`ha`)
- **Risk Score:** 85%
- **Matched Rule:** "Voting Hours & Queue" at 29% similarity — retrieved cross-lingually
- **AI Confidence:** 48% — right at the abstention threshold, shown to the reviewer as low confidence
- **What the rule says:** anyone in the queue at 2:30 PM must still be allowed to vote

### Scenario 4: Vague Claim (abstention)
**Input:** `"I heard something is wrong with the new voting app"`
- **Detected Language:** English (`en`)
- **Risk Score:** 20%
- **Nearest Fact:** "Voter FAQ: Misinformation" at 57% similarity, but nothing concrete to check
- **AI Confidence:** 44% — below the 48% abstention threshold
- **Outcome:** Queued for manual verification with `"No closely matching official INEC rule found."` This is the system declining to guess.

---

## API Endpoints (Developer Reference)

| Method | Endpoint | Purpose |
|--------|----------|---------|
| `GET` | `/api/v1/health` | API, DB, `pgvector`, embedding backend, and signing key check |
| `POST` | `/api/v1/claims/` | Ingest and triage a claim |
| `GET` | `/api/v1/claims/` | List claims (`status`, `cluster_id`, `language`, `search`, `sort_by`) |
| `GET` | `/api/v1/claims/stats` | Dashboard KPIs |
| `POST` | `/api/v1/claims/screen-media` | Track 1D media screening + Track 1C manifest |
| `GET` | `/api/v1/narratives/` | List trending narratives |
| `POST` | `/api/v1/facts/search` | Vector + fallback search over INEC rules |
| `POST` | `/api/v1/reviews/` | Save reviewer decision (`X-Reviewer-Key`) |
| `POST` | `/api/v1/provenance/sign` | Sign official statement (`X-Reviewer-Key`) |
| `POST` | `/api/v1/provenance/verify` | Verify text provenance seal |
| `POST` | `/api/v1/provenance/verify-file` | Verify uploaded file against JSON seal |
| `POST` | `/api/v1/simulate/run` | Load demo data |
| `POST` | `/api/v1/simulate/reset` | Clear demo data |
| `GET` | `/docs` | Swagger UI (FastAPI auto-docs) |

---

## Troubleshooting

**Q: Dashboard won't load?**  
A: Check Docker containers: `docker ps | grep sentinel`. Ensure port `8000` is not in use.

**Q: "Database connection error"?**  
A: Wait for `sentinel_postgres` healthcheck. First startup takes ~30 seconds. Check logs: `docker logs sentinel_api`.

**Q: "Vision AI not configured"?**  
A: Deterministic Track 1D forensics (`dhash`, EXIF, PNG/XMP AI markers, downsampled ELA, GPS presence) always run locally. Vision OCR is optional — set `AZURE_OPENAI_ENDPOINT` + `AZURE_OPENAI_API_KEY` (or `GEMINI_API_KEY`) in `.env` to enable.

**Q: Can I deploy to production?**  
A: See `docs/ARCHITECTURE.md` and `docs/SAFETY_AND_LIMITATIONS.md` for security hardening (`ENVIRONMENT=production`, non-default `SECRET_KEY` and `REVIEWER_API_KEY`, Redis-backed rate limiting). This is a **hackathon prototype**—not approved for live operational election monitoring without independent auditing.

---

**Built for #AI4Elections Hackathon by Sently AI Labs**  
Victor Okpe · Jezreal Momoh · Joy Umofia  
Privacy-Safe (NDPA 2023) · Transparent · Human-Centered
