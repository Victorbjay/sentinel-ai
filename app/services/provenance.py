import hashlib
import hmac
import json
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Union
from app.core.config import settings

MANIFEST_VERSION = "sently-c2pa-lite/1.0"
CLAIM_GENERATOR = "Sently AI Provenance Engine (Track 1C)"

_PROVENANCE_LABELS = {"sently.electoral_provenance", "sentinel.electoral_provenance"}


def compute_sha256(content: Union[bytes, str]) -> str:
    """Computes full SHA-256 hex digest for text (UTF-8) or binary media bytes."""
    data = content.encode("utf-8") if isinstance(content, str) else content
    return hashlib.sha256(data).hexdigest()


def _canonical_payload_bytes(manifest_body: Dict[str, Any]) -> bytes:
    """Serializes manifest claims deterministically for HMAC signing and verification."""
    return json.dumps(manifest_body, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _sign_body(manifest_body: Dict[str, Any]) -> str:
    key = settings.SECRET_KEY.encode("utf-8")
    return hmac.new(key, _canonical_payload_bytes(manifest_body), hashlib.sha256).hexdigest()


def create_provenance_manifest(
    content: Union[bytes, str],
    publisher: str,
    asset_type: str = "text/plain",
    title: Optional[str] = None,
    source_url: Optional[str] = None,
    extra_assertions: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """
    Track 1C Content Provenance: creates a lightweight C2PA-inspired verifiable
    provenance manifest binding content SHA-256, publisher identity, and timestamp
    via HMAC-SHA256. Supports official advisories and media screening artifacts.
    """
    content_hash = compute_sha256(content)
    issued_at = datetime.now(timezone.utc).isoformat()
    manifest_id = f"urn:sently:c2pa:{content_hash[:16]}"

    assertions: List[Dict[str, Any]] = [
        {
            "label": "c2pa.actions",
            "data": {"action": "c2pa.published", "when": issued_at},
        },
        {
            "label": "sently.electoral_provenance",
            "data": {
                "publisher": publisher.strip(),
                "asset_type": asset_type,
                "title": title,
                "source_url": source_url,
                "nonpartisan_attestation": True,
            },
        },
    ]
    if extra_assertions:
        assertions.extend(extra_assertions)

    body: Dict[str, Any] = {
        "manifest_version": MANIFEST_VERSION,
        "manifest_id": manifest_id,
        "claim_generator": CLAIM_GENERATOR,
        "content_sha256": content_hash,
        "issued_at": issued_at,
        "assertions": assertions,
    }
    signature = _sign_body(body)

    return {
        **body,
        "signature_alg": "HMAC-SHA256",
        "signature": signature,
        "guardrail_notice": (
            "Provenance confirms content integrity and publisher signature only; "
            "it does not independently validate real-world events."
        ),
    }


def verify_provenance_manifest(
    content: Union[bytes, str],
    manifest: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Verifies a content-provenance manifest against supplied text or media bytes.
    Distinguishes malformed manifests, content tampering, invalid signatures, and valid manifests.
    Accepts both sently.* and legacy sentinel.* assertion labels.
    """
    if not isinstance(manifest, dict):
        return {
            "verified": False,
            "status": "malformed_manifest",
            "reason": "Manifest must be a JSON object.",
            "computed_sha256": compute_sha256(content),
        }

    required_fields = (
        "manifest_version",
        "manifest_id",
        "claim_generator",
        "content_sha256",
        "issued_at",
        "assertions",
        "signature",
    )
    missing = [f for f in required_fields if f not in manifest]
    if missing:
        return {
            "verified": False,
            "status": "malformed_manifest",
            "reason": f"Manifest missing required fields: {', '.join(missing)}",
            "computed_sha256": compute_sha256(content),
        }

    if not isinstance(manifest.get("assertions"), list):
        return {
            "verified": False,
            "status": "malformed_manifest",
            "reason": "Manifest assertions field must be a list.",
            "computed_sha256": compute_sha256(content),
            "manifest_id": manifest.get("manifest_id"),
        }

    sig_alg = manifest.get("signature_alg")
    if sig_alg is not None and sig_alg != "HMAC-SHA256":
        return {
            "verified": False,
            "status": "malformed_manifest",
            "reason": f"Unsupported signature algorithm: {sig_alg}",
            "computed_sha256": compute_sha256(content),
            "manifest_id": manifest.get("manifest_id"),
        }

    computed_hash = compute_sha256(content)
    expected_hash = str(manifest.get("content_sha256", ""))
    hash_matches = hmac.compare_digest(computed_hash, expected_hash)

    body = {
        "manifest_version": manifest["manifest_version"],
        "manifest_id": manifest["manifest_id"],
        "claim_generator": manifest["claim_generator"],
        "content_sha256": manifest["content_sha256"],
        "issued_at": manifest["issued_at"],
        "assertions": manifest["assertions"],
    }
    expected_sig = _sign_body(body)
    provided_sig = str(manifest.get("signature", ""))
    sig_valid = hmac.compare_digest(expected_sig, provided_sig)

    if not sig_valid:
        return {
            "verified": False,
            "status": "invalid_signature",
            "reason": "Manifest cryptographic signature could not be verified (unknown signer or altered manifest).",
            "hash_matches": hash_matches,
            "computed_sha256": computed_hash,
            "manifest_id": manifest.get("manifest_id"),
        }

    if not hash_matches:
        return {
            "verified": False,
            "status": "tampered_content",
            "reason": "Manifest signature is valid, but content SHA-256 does not match (content has been modified).",
            "hash_matches": False,
            "computed_sha256": computed_hash,
            "expected_sha256": expected_hash,
            "manifest_id": manifest.get("manifest_id"),
        }

    publisher = None
    for assertion in manifest.get("assertions", []):
        if isinstance(assertion, dict) and assertion.get("label") in _PROVENANCE_LABELS:
            publisher = (assertion.get("data") or {}).get("publisher")
            break

    return {
        "verified": True,
        "status": "verified",
        "reason": "Content SHA-256 and provenance signature match an unaltered official communication.",
        "hash_matches": True,
        "computed_sha256": computed_hash,
        "manifest_id": manifest.get("manifest_id"),
        "publisher": publisher,
        "issued_at": manifest.get("issued_at"),
    }
