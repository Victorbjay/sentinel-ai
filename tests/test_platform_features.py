import io
import json
from fastapi.testclient import TestClient
from PIL import Image
import pytest

from app.core.config import settings
from app.core.limiter import limiter
from app.core.security import authenticate_reviewer_token
from app.main import app
from app.models.claim import ClaimLanguage
from app.services.media_screening import inspect_image_metadata, screen_media_artifact
from app.services.nlp.multilingual import (
    clean_and_normalize_text,
    compute_claim_risk_score,
    detect_language,
    process_claim_text,
)
from app.services.provenance import create_provenance_manifest, verify_provenance_manifest


def _make_sample_png_bytes() -> bytes:
    buf = io.BytesIO()
    img = Image.new("RGB", (64, 64), color=(14, 165, 233))
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_multilingual_benchmark_all_languages():
    """Verifies language detection and risk classification across custom ha/yo/ig claims."""
    with open("data/test/multilingual_test_claims.jsonl", "r", encoding="utf-8") as f:
        records = [json.loads(line) for line in f if line.strip()]

    assert len(records) == 30
    for rec in records:
        cleaned, lang = process_claim_text(rec["text"])
        assert lang.value == rec["language"], f"Wrong language for {rec['claim_id']}"
        risk = compute_claim_risk_score(rec["text"], cleaned)
        if rec["label"] in ("false", "misleading"):
            assert risk >= 0.50, f"Missed harmful claim {rec['claim_id']}"
        elif rec["label"] == "true":
            assert risk < 0.50, f"False positive on true claim {rec['claim_id']}"
        elif rec["label"] == "unverifiable":
            assert risk < 0.70, f"Should abstain on unverifiable claim {rec['claim_id']}"


def test_adversarial_obfuscation_and_homoglyphs():
    """Ensures zero-width characters and punctuated acronyms do not evade detection."""
    obfuscated = "B\u200b.V.A.S don spoil for PU 014, I-Re-V hacked — go house!"
    cleaned = clean_and_normalize_text(obfuscated)
    assert "Bimodal Voter Accreditation System" in cleaned
    assert "INEC Result Viewing Portal" in cleaned
    assert "\u200b" not in cleaned
    assert compute_claim_risk_score(obfuscated, cleaned) >= 0.85


def test_hausa_no_false_pidgin_match_and_positive_status():
    """Regressions: 'ina so' must not match Pidgin 'na so', and working BVAS in Hausa stays low risk."""
    hausa_query = "Na yi rajista a wannan unguwa amma ina so in yi zabe a wata unguwa."
    assert detect_language(hausa_query) == ClaimLanguage.HAUSA

    hausa_ok = "Na'urar BVAS tana aiki daidai a rumfar mu, babu matsala."
    cleaned, lang = process_claim_text(hausa_ok)
    assert lang == ClaimLanguage.HAUSA
    assert compute_claim_risk_score(hausa_ok, cleaned) < 0.50


def test_provenance_manifest_sign_and_verify_text():
    text = "INEC confirms polls open 8:30 AM and voters in the queue at 2:30 PM will vote."
    manifest = create_provenance_manifest(
        content=text,
        publisher="INEC Voter Education Desk",
        title="Polling Hours Advisory",
        source_url="https://inecnigeria.org",
    )
    ok = verify_provenance_manifest(text, manifest)
    assert ok["verified"] is True
    assert ok["status"] == "verified"
    assert ok["publisher"] == "INEC Voter Education Desk"

    tampered = verify_provenance_manifest(text + " Polls cancelled!", manifest)
    assert tampered["verified"] is False
    assert tampered["status"] == "tampered_content"

    forged_manifest = {**manifest, "signature": "0" * 64}
    forged = verify_provenance_manifest(text, forged_manifest)
    assert forged["verified"] is False
    assert forged["status"] == "invalid_signature"


@pytest.mark.asyncio
async def test_media_screening_includes_provenance_and_rejects_corrupt():
    png_bytes = _make_sample_png_bytes()
    result = await screen_media_artifact(png_bytes, "sample_flyer.png", "image/png")
    assert result["metadata"]["format"] == "PNG"
    assert result["metadata"]["dimensions"] == "64x64"
    assert result["provenance"]["content_sha256"] == result["metadata"]["sha256"]
    assert verify_provenance_manifest(png_bytes, result["provenance"])["verified"] is True

    with pytest.raises(ValueError):
        inspect_image_metadata(b"not-an-image-payload", "fake.jpg")


def test_rbac_token_authentication(monkeypatch):
    monkeypatch.setattr(
        settings,
        "REVIEWER_TOKENS",
        "tok_lead_1:lead_fact_checker:Amina,tok_obs_2:field_observer:Chidi",
    )
    lead = authenticate_reviewer_token("tok_lead_1")
    assert lead["role"] == "lead_fact_checker"
    assert lead["name"] == "Amina"
    assert lead["auth_mode"] == "token_rbac"

    obs = authenticate_reviewer_token("tok_obs_2")
    assert obs["role"] == "field_observer"
    assert obs["name"] == "Chidi"

    legacy = authenticate_reviewer_token("sentinel-observer-2026")
    assert legacy["auth_mode"] == "shared_key"


def test_api_security_headers_validation_and_provenance_endpoints():
    limiter.reset()
    client = TestClient(app)

    # Check OWASP security headers and info + dashboard endpoints
    info_resp = client.get("/api/v1/info")
    assert info_resp.status_code == 200
    assert info_resp.headers.get("X-Content-Type-Options") == "nosniff"
    assert info_resp.headers.get("X-Frame-Options") == "DENY"

    dash_resp = client.get("/")
    assert dash_resp.status_code == 200
    assert 'closedby="any"' in dash_resp.text
    assert "Verify an Official Statement" in dash_resp.text

    # Reject short/oversized claim text via Pydantic validation
    bad_claim = client.post("/api/v1/claims/", json={"raw_text": "hi"})
    assert bad_claim.status_code == 422

    # Reject invalid image upload with 400
    bad_media = client.post(
        "/api/v1/claims/screen-media",
        files={"file": ("evil.jpg", b"not-a-valid-image", "image/jpeg")},
    )
    assert bad_media.status_code == 400

    # Unauthorized provenance signing rejected with 401
    unauth = client.post(
        "/api/v1/provenance/sign",
        json={"text": "Official INEC update on polling hours.", "publisher": "INEC"},
    )
    assert unauth.status_code == 401

    # Authorized provenance sign + verify round-trip
    signed = client.post(
        "/api/v1/provenance/sign",
        headers={"X-Reviewer-Key": "sentinel-observer-2026"},
        json={"text": "Official INEC update on polling hours.", "publisher": "INEC"},
    )
    assert signed.status_code == 200
    manifest = signed.json()["manifest"]

    verified = client.post(
        "/api/v1/provenance/verify",
        json={"text": "Official INEC update on polling hours.", "manifest": manifest},
    )
    assert verified.status_code == 200
    assert verified.json()["verified"] is True


def test_api_rate_limiting_triggers_429(monkeypatch):
    limiter.reset()
    client = TestClient(app)

    # Exhaust 60/minute default limit on /provenance/verify
    last_status = None
    for _ in range(62):
        resp = client.post(
            "/api/v1/provenance/verify",
            json={"text": "sample", "manifest": {}},
        )
        last_status = resp.status_code
        if last_status == 429:
            assert resp.json()["error"]["code"] == "rate_limit_exceeded"
            break
    assert last_status == 429
    limiter.reset()
