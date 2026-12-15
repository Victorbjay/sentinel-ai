# Methodology: Sently AI

## 1. Architecture & Pipeline
1. **Privacy-First Ingestion & Multilingual Normalization (`app/services/nlp/multilingual.py`):**
   - Strips zero-width/invisible Unicode characters (`\u200b-\u200f`, `\u202a-\u202e`, `\u2060-\u206f`, `\ufeff`, `\u00ad`) **before** PII regex matching so zero-width insertions cannot evade redaction.
   - Applies pre-storage `scrub_pii()` to **both** `raw_text` and `cleaned_text`: redacts URLs (`[URL_REDACTED]`), emails, `@handles`, Nigerian phone numbers (`+234`, `234`, `0`, and hyphenated/spaced variants), and 11-digit IDs/NINs (NDPA 2023 compliance), and pseudonymizes reporter tags via `blake2b`.
   - Normalizes NFKC forms and Cyrillic confusable homoglyphs (`а`, `е`, `о`, `р`, `с`, `і`, `х`, `у`), unwraps punctuated acronyms (`B.V.A.S`, `I-Re-V`, `P.V.C`), and expands Nigerian electoral acronyms (`PU`, `BVAS`, `IReV`, `PVC`, `LGA`, `REC`).
   - Detects language across English (`en`), Nigerian Pidgin (`pcm`), Hausa (`ha`), Yoruba (`yo`), and Igbo (`ig`) using diacritic-stripped, boundary-safe lexical scoring.
2. **Track 1A Claim Triage:**
   - Computes risk score (`0.0–1.0`) across bidirectional multilingual electoral threat patterns (catching postponement/cancellation/rigging/BVAS claims regardless of subject-verb word order) and combines it with viral `spread_score` and `synthetic_media_attached` to rank the riskiest claims first.
3. **Track 1B Real-Time Semantic Clustering (`app/services/clustering.py`, `app/services/embeddings.py`):**
   - Encodes normalized claims into 384-dimensional L2-normalized vectors using thread-safe ONNX `fastembed` (`sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`) offloaded via `asyncio.to_thread` (`generate_embedding_async`), with optional `EMBEDDING_THREADS` tuning.
   - Matches against active `NarrativeCluster` centroids in PostgreSQL `pgvector` (`cosine_distance <= 0.48`) using row-level locking (`with_for_update()`), incrementally updating cluster centroids, volume, velocity (`/hr`), and threat level.
   - When `semantic_model_available()` is `False`, skips hash-vector clustering and routes claims to an `"Unclustered (Semantic Model Offline)"` bucket (`embedding = None`) without polluting centroids.
4. **Vector RAG, Keyword Fallback & Explainability (`app/services/rag.py`, `app/services/explainer.py`):**
   - Queries 40 seeded authoritative entries (20 Electoral Act 2022 & INEC rules + 20 multilingual voter FAQs indexed across `en`, `pcm`, `ha`, `yo`, `ig`) in `pgvector` (`min_similarity = 0.25`, `match_type = "semantic"`).
   - When the semantic model is offline or vector search yields no semantic matches, falls back to stopword-filtered keyword matching honoring `topic_filter` (`match_type = "keyword_fallback"`, capped `<= 0.42`).
   - Applies confidence-based abstention (`confidence < 0.48`, or `confidence = 0.0` / `matched_facts = []` when the semantic model is offline) to defer uncertain claims to human fact-checkers, skips external LLM calls during abstention/degraded mode, and generates 5-language clarification drafts (`en`, `pcm`, `ha`, `yo`, `ig`) with optional Azure OpenAI (`gpt-4o-mini`) or Gemini 2.0 Flash (`x-goog-api-key` header) rationale enhancement.
5. **Track 1C Content Provenance (`app/services/provenance.py`):**
   - Issues and verifies C2PA-inspired SHA-256 + HMAC-SHA256 manifests (`sently-c2pa-lite/1.0`, `urn:sently:c2pa:...`, `sently.electoral_provenance`, `sently.signer`) for official text advisories and uploaded media artifacts (`POST /api/v1/provenance/sign`, `/verify`, `/verify-file`), while validating legacy `sentinel.*` assertion labels for backward compatibility.
6. **Track 1D Synthetic Media Screening (`app/services/media_screening.py`):**
   - Streams uploads up to `5 MB`, enforces a `25,000,000` pixel decompression-bomb cap via Pillow, derives canonical MIME type from `img.format`, computes a 64-bit `dhash` (`perceptual_hash`), inspects PNG text chunks and raw XMP/C2PA/editing markers (`ai_markers`), computes advisory Error Level Analysis (`ela_summary` on a downsampled `<= 1024x1024` RGB copy), checks EXIF `GPSInfo` presence (`has_gps_metadata` without exposing coordinates), and outputs optional Azure OpenAI / Gemini Vision cues plus a guided verification checklist without making automated fake/real verdicts.

## 2. Evaluation Method
Evaluated via `scripts/evaluate.py` on the official 300-claim synthetic benchmark (`data/official/misinformation_claims_synthetic.jsonl`) and the 30-claim Nigerian regional benchmark (`data/test/multilingual_test_claims.jsonl`), comparing against a 5-fold stratified `TfidfVectorizer` + `LogisticRegression` baseline across per-language precision/recall/F1, abstention rate on `unverifiable` claims, cluster compression ratio, cross-lingual similarity, and adversarial obfuscation/code-switching perturbations.
