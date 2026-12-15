# Datasheet: Sently AI Datasets

1. **Motivation:** Used to seed authoritative Nigerian electoral rules and evaluate Track 1 claim triage, clustering, and multilingual fact-checking without touching live voter or institutional data.
2. **Composition:**
   - `data/seeds/inec_verified_facts.json`: 20 curated INEC Electoral Act 2022 & Regulations rules (`topic`, `claim_summary`, `official_fact`, `official_source`, `source_url`).
   - `data/official/voter_info_faq_multilingual.csv`: 20 official `#AI4Elections` synthetic/public voter FAQs in `en`, `pcm_draft`, `ha`, `yo`, `ig`, with `answer_en`. All five language columns (`en`, `pcm_draft`, `ha`, `yo`, `ig`) are combined into `embedding_text` during seeding/startup refresh (`refresh_faq_embeddings_if_stale`) while preserving the source CSV untouched.
   - `data/official/misinformation_claims_synthetic.jsonl`: 300 official `#AI4Elections` synthetic claims (`claim_id`, `text`, `label`, `language`, `channel`, `synthetic_media_attached`, `spread_score`).
   - `data/test/multilingual_test_claims.jsonl`: 30 team-curated synthetic Nigerian regional claims (10 Hausa `ha`, 10 Yoruba `yo`, 10 Igbo `ig`) across `false`, `true`, `misleading`, and `unverifiable` labels.
   - **Personal data:** None. All claims are 100% synthetic.
3. **Collection process:** Provided by Rise Networks `#AI4Elections` Hackathon starter repository (`Rise-Networks-AI-Labs/-AI4Elections-Hackathon`) and public INEC 2022 Regulations & Electoral Act 2022 text.
4. **Preprocessing:** Zero-width Unicode stripping, Cyrillic homoglyph normalization, acronym expansion (`PU`, `BVAS`, `IReV`, `PVC`, `LGA`, `REC`), Unicode diacritic normalization, and pre-storage PII regex scrubbing (`scrub_pii` + `blake2b` author pseudonymization).
5. **Uses:** Benchmarking claim triage, semantic clustering, and RAG retrieval. Must not be used to train partisan classifiers or profile real individuals.
6. **Distribution:** CC BY 4.0 (documentation and synthetic data) via `github.com/Victorbjay/sentinel-ai`.
7. **Maintenance:** Maintained by Sently AI Labs; re-seeded idempotently via `scripts/seed_db.py` (and startup `seed_if_empty` / `refresh_faq_embeddings_if_stale`).
8. **Known limitations and biases:** `misinformation_claims_synthetic.jsonl` covers `en` and `pcm` (with 105 `pcm`-labeled rows written in standard English prose), while `data/test/multilingual_test_claims.jsonl` provides an initial 30-claim synthetic benchmark for `ha`, `yo`, and `ig`. Larger native-speaker annotated regional corpora are still needed prior to field pilot.
