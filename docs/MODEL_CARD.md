# Model / System Card: Sently AI

## Summary
- **Name:** Sently AI Electoral Misinformation & Narrative Monitor
- **Version:** 0.3.0 (`2026-12-15`)
- **Authors:** Sently AI Labs — Victor Okpe, Jezreal Momoh, Joy Umofia
- **System Type:** Hybrid Multilingual NLP + ONNX Multilingual Embeddings (`fastembed` `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`, 384-dim) + `pgvector` Cosine RAG & Clustering + Track 1C Provenance Manifests + Track 1D Deterministic Media Screening (`dhash`, AI markers, downsampled ELA, GPS privacy check) + Optional Azure OpenAI (`gpt-4o-mini`) / Gemini 2.0 Flash Explainer & Vision Assistant.

## Intended use
- **Primary Users:** Accredited election observers, fact-checking newsrooms, CSOs, and INEC information desk officers.
- **Intended Tasks:** Claim triage (ranking risky rumors), semantic narrative clustering, retrieval of official INEC guidelines, guided media metadata screening, cryptographic provenance signing/verification, and drafting 5-language clarifications for human approval.
- **Out-of-Scope Uses:** Auto-declaring election results, determining voter eligibility, making legal findings of fraud, auto-labeling media as fake/real, micro-targeting voters, or auto-publishing debunks without human review.

## Training and data
- **Knowledge Base:** 20 INEC Electoral Act 2022 / Regulations rules (`data/seeds/inec_verified_facts.json`) + 20 official multilingual voter FAQs (`data/official/voter_info_faq_multilingual.csv`, indexed across `en`, `pcm`, `ha`, `yo`, and `ig`).
- **Evaluation Benchmark:** 300 official synthetic claims (`data/official/misinformation_claims_synthetic.jsonl`) + 30 regional Nigerian-language synthetic claims (`data/test/multilingual_test_claims.jsonl` across `ha`, `yo`, `ig`, 100% synthetic, zero personal data). See [DATASHEET.md](./DATASHEET.md).

## Evaluation
From the latest `scripts/evaluate.py` run (see [EVALUATION_REPORT.md](./EVALUATION_REPORT.md) for full slice and adversarial breakdowns):
- **Combined F1 (`en`+`pcm`+`ha`+`yo`+`ig`, n=275):** `1.000` (Precision `1.000`, Recall `1.000`, vs. `0.982` 5-fold TF-IDF baseline)
- **Official Benchmark (`en`+`pcm`, n=248):** F1 `1.000` (Precision `1.000`, Recall `1.000`)
- **Regional Benchmark (`ha`+`yo`+`ig`, n=27):** F1 `1.000` (Precision `1.000`, Recall `1.000`; outperforms TF-IDF `0.800`–`0.875`)
- **Abstention on `unverifiable` claims:** `55/55` (`100.0%`)
- **Cluster Compression (official n=300):** `4` narrative clusters (`98.7%` reduction)
- **Average End-to-End Latency:** `14.20 ms/claim`

## Error analysis
- **False Positives:** Urgent-sounding logistical reports (e.g., delayed materials) that also mention rigging-adjacent words can trigger medium/high risk; mitigated by mandatory human review (`pending_human_review`).
- **False Negatives:** Novel slang or unseen low-resource Hausa/Yoruba/Igbo idioms outside lexical patterns can receive lower lexical risk scores, though multilingual vector clustering still groups related claims.

## Fairness and bias
Tested across `en`, `pcm`, `ha`, `yo`, and `ig` samples. Switched to `paraphrase-multilingual-MiniLM-L12-v2` (from English-only `all-MiniLM-L6-v2`) alongside diacritic stripping, Cyrillic homoglyph normalization, and regional electoral lexicons to reduce English-only bias; however, Nigerian low-resource dialects (`ha`, `yo`, `ig`) remain underrepresented in general pretraining corpora and require human-annotated validation before field pilots.

## Uncertainty and abstention
Confidence combines vector similarity (`0.65` weight) and risk signal (`0.35` weight). Whenever `confidence < 0.48` or no INEC rule exceeds `min_similarity = 0.25`, Sently AI sets `should_abstain = True`, skips external LLM generation, and escalates for manual human verification. When `semantic_model_available()` is `False`, Sently AI enforces `confidence_score = 0.0`, `should_abstain = True`, `matched_facts = []`, and reports `"status": "degraded"` in `/api/v1/health`.

## Human oversight
Every ingested claim defaults to `pending_human_review`. Accredited reviewers inspect rationale, confidence score, INEC provenance, and 5-language draft replies in the Observer Console before recording an immutable `HumanReviewAudit` decision.

## Ethical and legal considerations
Strictly nonpartisan, NDPA 2023 compliant (pre-storage `scrub_pii` on both `raw_text` and `cleaned_text` + `blake2b` author pseudonymization + GPS coordinate suppression), never accesses live INEC systems, and includes explicit disclosures of third-party AI tools (FastEmbed ONNX, optional Azure OpenAI `gpt-4o-mini` / Gemini 2.0 Flash).

## Maintenance
Issues and updates tracked at `github.com/Victorbjay/sentinel-ai`. Knowledge base facts can be updated idempotently via `scripts/seed_db.py`.
