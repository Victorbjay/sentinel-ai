# Sently AI — Hackathon Submission

**Team:** Sently AI Labs  
**Track:** Track 1 — AI and Trustworthy Electoral Information (1A Claim Triage, 1B Multilingual Clustering & RAG, 1C Content Provenance, 1D Synthetic Media Screening)  
**Project:** Real-Time Electoral Misinformation, Provenance & Narrative Monitoring Engine

---

## Executive Summary

Sently AI is a **complete, production-deployed platform** (running on Azure Container Apps `sentinel-ai-app` at `0.5 CPU / 1 Gi` with Neon PostgreSQL 16 + `pgvector`) for accredited election observers to triage election misinformation in real time, cluster narratives across 5 Nigerian languages, cross-reference claims against official INEC rules, sign/verify Track 1C content provenance seals, screen Track 1D media artifacts, and record auditable human-in-the-loop verdicts.

### What You Can Do Right Now

```bash
docker compose up -d --build
```

Then visit **http://localhost:8000**, open **Demo Controls ▾**, and click **"Test Platform (Sample Rumors)"** to load sample election rumors.

**Time to see it working: 2 minutes**

---

## Why Sently AI Stands Out

### 1. **Multilingual from Day 1 (5 Nigerian Languages)**
- English (`en`), Nigerian Pidgin (`pcm`), Hausa (`ha`), Yoruba (`yo`), and Igbo (`ig`)
- Diacritic-stripped lexical detection, Cyrillic homoglyph defense, and bidirectional threat patterns
- **1.000 Combined F1** across all 5 languages on the evaluation benchmark (`0.800–0.875` TF-IDF baseline on `ha`/`yo`/`ig`)
- Generates ready-to-share replies in all 5 languages, including on abstained/unverified claims

### 2. **Vector Semantics, Not Fragile Keywords**
- Clusters `"BVAS spoil"` = `"BVAS broken"` = `"BVAS don fail"` (`300` claims -> `4` clusters, **98.7% compression**)
- `pgvector` cosine similarity at `0.52` threshold with row-locked updates (`with_for_update()`)
- 384-dimensional thread-safe FastEmbed ONNX (`paraphrase-multilingual-MiniLM-L12-v2`) running locally with zero external API latency
- Clean semantic-offline abstention (`confidence_score = 0.0`, `should_abstain = True`, `matched_facts = []`) if the model is unavailable

### 3. **Official INEC Integration & Grounded RAG**
- Cross-references every claim (`min_similarity = 0.25`, plus stopword-safe keyword fallback) against:
  - Electoral Act 2022 & INEC Regulations (20 rules)
  - Multilingual voter FAQs (20 entries indexed across `en`, `pcm`, `ha`, `yo`, `ig`)
- Shows match confidence and authoritative source citations; optional Azure OpenAI (`gpt-4o-mini`) or Gemini 2.0 Flash enhancement (never called during abstention)

### 4. **Track 1C Content Provenance & Track 1D Media Screening**
- **Track 1C:** Issues and verifies `sently-c2pa-lite/1.0` SHA-256 + HMAC-SHA256 manifests for text advisories and binary files (with backward-compatible verification of legacy `sentinel.*` seals)
- **Track 1D:** Bounded `5 MB` streaming reads, `25M`-pixel decompression-bomb cap, canonical MIME derivation, 64-bit `dhash` perceptual hash, PNG/XMP/C2PA AI-generator marker inspection, downsampled `1024x1024` advisory ELA summary, EXIF `GPSInfo` privacy warning, and optional Vision OCR

### 5. **Human-Centric Design & NDPA 2023 Compliance**
- **No autonomous declarations** — always initializes as `pending_human_review`, `55/55` (`100%`) abstention on unverifiable claims
- Pre-storage `scrub_pii()` redacts URLs, emails, `@handles`, `+234`/formatted Nigerian phones, and 11-digit NINs on **both** `raw_text` and `cleaned_text`; `blake2b` hashes reporter tags
- Never probes live INEC BVAS, IReV, or voter registers
- Observer RBAC (`X-Reviewer-Key` + `REVIEWER_TOKENS`, `503` fail-closed in production) and immutable `HumanReviewAudit` trail

### 6. **Low-Bandwidth 3-Tab Observer Console**
- Vanilla HTML/CSS/JS (zero build step, zero external CDNs, works on field connections)
- Responsive layout, keyboard/arrow-key tab navigation, `<dialog closedby="any">` review drawer, and `sently_*` localStorage keys (with automatic migration from legacy `sentinel_*` keys)

---

## Platform Overview (3-Tab Observer Console)

### **Dashboard KPIs**
Real-time counts from `GET /api/v1/claims/stats`:
- **Reports Checked** · **Pending Review** · **Trending Narratives** · **Urgent Alerts**

### **Tab 1 — `1. Triage Queue (Analyst)`**
- **Trending Narratives** on the left (volume, `/hr` velocity, threat level; click to filter the queue)
- **Reports Queue** on the right with sort order (`Riskiest first` / `Most recent`), status filter (`Needs review`, `Being Checked`, `False Rumor`, `Misleading`, `Verified`, `Not Sure Yet`), and server-side **Language Filter Pills** (`en`, `pcm`, `ha`, `yo`, `ig`)
- **Review & Decide** slide-over drawer displaying plain-English rationale, AI confidence & abstention threshold, risk/spread scores, matched INEC rules, 5-language copyable replies, verdict form, and immutable audit history

### **Tab 2 — `2. Check a Rumor / Media (Observer)`**
- **Text Claim / Image or Flyer** mode toggle with 5-language sample chips
- Displays `should_abstain` and `confidence_score` alongside matched INEC rules, copyable `?claim=ID` status link, and **My Recent Checks** tracker
- **Image or Flyer** view surfaces Track 1D `automated_cues`, `perceptual_hash`, `sha256_prefix`, `ai_markers`, `ela_summary`, `has_gps_metadata`, `exif_summary`, and Track 1C manifest details

### **Tab 3 — `3. INEC Fact Base & Provenance`**
- **Search Official INEC Facts** (`BVAS`, `IReV`, `2:30 PM`, `PVC`)
- **Verify an Official Statement** with three Track 1C workflows:
  1. **Verify Statement** (paste statement + seal, or click one-click sample tamper test)
  2. **Verify File & Seal** (`POST /api/v1/provenance/verify-file`)
  3. **Sign Official Statement** (`POST /api/v1/provenance/sign`, requiring `X-Reviewer-Key`)

---

## Benchmark Summary (`scripts/evaluate.py`)

| Metric | Sently AI Result | Notes |
|---|---|---|
| Combined F1 (`en`+`pcm`+`ha`+`yo`+`ig`, n=275) | **1.000** (P `1.000`, R `1.000`) | Up from `0.904` baseline; vs. `0.982` 5-fold TF-IDF |
| Regional F1 (`ha`+`yo`+`ig`, n=27) | **1.000** | Outperforms TF-IDF (`0.800–0.875`) |
| `unverifiable` Abstention | **55/55 (100.0%)** | Zero autonomous false flags on unverifiable claims |
| Cluster Compression (n=300) | **4 clusters (98.7%)** | Collapses duplicate viral variations |
| Adversarial Obfuscation Consistency | **95.0%–100.0%** | `100.0%` on punctuated acronyms & zero-width chars |
| Average End-to-End Latency | **14.20 ms/claim** | Well within `0.5 CPU / 1 Gi` container budget |

---

## Technical Highlights

| Component | Implementation | Why It Works |
|---|---|---|
| **Backend** | FastAPI + asyncpg + SQLAlchemy 2 | Async ingestion within `0.5 CPU / 1 Gi` footprint |
| **Database** | PostgreSQL 16 + `pgvector` (Neon / Docker) | Native vector similarity + savepoint-safe HNSW indexes |
| **Embeddings** | Thread-safe FastEmbed ONNX (`paraphrase-multilingual-MiniLM-L12-v2`) | Offline 384-d multilingual vectors; zero API latency |
| **NLP** | Multilingual preprocessor + pre-storage `scrub_pii` | Bidirectional patterns, homoglyph defense, NDPA 2023 scrubbing |
| **Track 1C / 1D** | `sently-c2pa-lite/1.0` + Pillow deterministic forensics | Tamper-evident seals + `dhash`/AI markers/ELA/GPS checks |
| **LLM (Optional)** | Azure OpenAI `gpt-4o-mini` -> Gemini 2.0 Flash -> Grounded fallback | Grounded explanations; never invoked on abstention |
| **Frontend** | Pure HTML/CSS/JS (3-tab console) | Low-bandwidth, accessible, instant load |
| **Security** | `X-Reviewer-Key` RBAC, proxy-aware `slowapi`, CSP + OWASP headers | Production `503` fail-closed auth + immutable audit logs |

---

## Live Demo & Infrastructure Notes

- **Repository:** `Victorbjay/sentinel-ai` (Docker image: `ghcr.io/victorbjay/sentinel-ai`, Azure Container Apps: `sentinel-ai-app` in `rg-ai4elections-team-Sently`)
- **Demo Observer Key:** `sentinel-observer-2026` (supports per-reviewer RBAC via `REVIEWER_TOKENS`)
- **Rate Limits:** `20/minute` ingestion, media screening, provenance signing/file verify, fact/narrative creation; `60/minute` search, text verify, and review
- **Local DB inspection:** `psql localhost:5432 -U sentinel -d sentinel_db`
- **Container logs:** `docker logs sentinel_api`
- **Automated Verification:** `pytest tests/ -v` + `python scripts/evaluate.py` (enforced by `Sently AI CI` on push/PR)

---

**Built for #AI4Elections by Sently AI Labs**  
Victor Okpe · Jezreal Momoh · Joy Umofia  
Enabling Transparent, Privacy-Safe (NDPA 2023), Multilingual Election Monitoring
