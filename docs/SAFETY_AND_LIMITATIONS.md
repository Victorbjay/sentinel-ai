# Safety, Privacy and Limitations Statement

## 1. Compliance with hackathon rules
- [x] No live/institutional system accessed or tested (zero live INEC BVAS, IReV, or voter register probing)
- [x] Only synthetic, public or authorised data
- [x] Nonpartisan; no persuasion or microtargeting
- [x] Human oversight for consequential decisions (`pending_human_review` mandatory)

## 2. Risk register
| Risk | Who could be harmed | Likelihood | Impact | Mitigation | Residual |
|---|---|---|---|---|---|
| False positive (legitimate report flagged) | Citizens / observers | Medium | Medium | Mandatory `pending_human_review` gate; no auto-blocking or public labeling | Low |
| False negative (missed rumor) | Voters (suppression/panic) | Medium | High | Bidirectional multilingual lexical rules + semantic clustering + priority triage | Medium |
| Bias against language/group | Hausa/Yoruba/Igbo/Pidgin speakers | Medium | Medium | Diacritic-aware detection + 5-language FAQ indexing & clarification templates + per-language eval | Medium |
| Privacy breach / re-identification | Reporters / social users | Low | High | Pre-storage `scrub_pii()` on **both** `raw_text` and `cleaned_text` + `blake2b` pseudonymization + GPS coordinate suppression | Low |
| Misuse by bad actors | Candidates / voters | Low | High | No partisan scoring, no result declaration, `X-Reviewer-Key` RBAC (fail-closed `503` in production), immutable `HumanReviewAudit` log | Low |
| Adversarial manipulation | Fact-checkers | Medium | Medium | Zero-width stripping, Cyrillic homoglyph normalization, acronym unwrapping, `min_similarity = 0.25` RAG threshold, stopword-safe fallback, abstention | Medium |
| Degraded/offline semantic model | Situation room staff | Low | High | Clean abstention (`confidence_score = 0.0`, `should_abstain = True`, `matched_facts = []`), no hash-vector DB pollution, `/api/v1/health` `"degraded"` warning | Low |
| Over-reliance by users | Situation room staff | Medium | High | Prominent Transparency Notice + `should_abstain` badge + mandatory human verdict form | Low |

## 3. Privacy and data protection (NDPA 2023)
No personal voter data is collected. Zero-width characters are stripped prior to regex evaluation, and URLs (`[URL_REDACTED]`), emails, `@mentions`, Nigerian phone numbers (including `+234` and formatted variants), and 11-digit IDs/NINs are scrubbed via `scrub_pii()` in **both** `raw_text` and `cleaned_text` prior to database persistence. Reporter tags containing emails, phone digits, or `@handles` are hashed via `blake2b`. Uploaded images are checked for EXIF `GPSInfo` presence (`has_gps_metadata`) without ever surfacing raw coordinates.

## 4. Operational footprint & known limitations
- **Container resource budget (`0.5 CPU / 1 Gi` on Azure Container Apps `sentinel-ai-app`):** Image screening enforces bounded `5 MB` streaming reads, a `25,000,000` pixel Pillow decompression-bomb cap, and downsampled (`<= 1024x1024`) ELA computation; ONNX embedding initialization is protected by a `threading.Lock` and offloaded via `asyncio.to_thread` (with optional `EMBEDDING_THREADS`).
- **Multilingual coverage:** `paraphrase-multilingual-MiniLM-L12-v2` significantly improves cross-lingual alignment over `all-MiniLM-L6-v2` (measured `0.65–0.83` cosine similarity across `pcm`/`ha`/`yo`/`ig` BVAS variants), but Nigerian low-resource dialects and heavy code-switching can still under-cluster without domain fine-tuning (e.g., AfroXLMR/AfriBERTa).
- **Track 1C/1D forensics scope:** Image screening (`POST /api/v1/claims/screen-media`) and Track 1C provenance (`POST /api/v1/provenance/*`) compute `dhash`, inspect EXIF/PNG/XMP/C2PA markers and downsampled ELA variance as advisory cues, and issue/verify HMAC-SHA256 C2PA-style integrity manifests (`sently.*` and legacy `sentinel.*`); they do not verify third-party hardware X.509/PKI C2PA certificates or prove deepfake manipulation autonomously.
- **Rate limiting (`slowapi`):** Currently uses in-memory storage per process with proxy-aware IP extraction; multi-worker production deployments should point `slowapi` at Redis.

## 5. Conditions for further testing
Before any field pilot: independent security audit, HTTPS/TLS reverse-proxy termination, Redis-backed rate limiting, expanded human-annotated Hausa/Yoruba/Igbo field datasets, WCAG 2.2 AA audit on low-end mobile devices, and formal INEC/CSO partner sign-off.

## 6. Statement
"This prototype is not approved for operational electoral deployment." Signed: Victor Okpe (Sently AI Labs), 2026-12-15.
