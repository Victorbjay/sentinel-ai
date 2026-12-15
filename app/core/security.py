import json
import logging
import secrets
from typing import Any, Dict, Optional
from fastapi import Header, HTTPException, status
from app.core.config import settings

logger = logging.getLogger(__name__)

_DEFAULT_DEV_SECRET_KEY = "sentinel_super_secret_dev_key_2026_elections"


def is_signing_key_configured() -> bool:
    """Returns True when a non-default SECRET_KEY is configured."""
    key = (settings.SECRET_KEY or "").strip()
    return bool(key) and key != _DEFAULT_DEV_SECRET_KEY


def warn_if_insecure_production_config() -> None:
    """Logs a non-secret startup warning when production runs with default dev signing key."""
    if (settings.ENVIRONMENT or "").strip().lower() == "production" and not is_signing_key_configured():
        logger.warning(
            "Production environment is using the default SECRET_KEY; set a strong SECRET_KEY for Track 1C provenance signing."
        )


def _parse_reviewer_tokens(raw_tokens: str) -> Dict[str, Dict[str, str]]:
    """Parses optional per-user RBAC tokens from JSON or comma-separated token:role:name entries."""
    parsed: Dict[str, Dict[str, str]] = {}
    cleaned = (raw_tokens or "").strip()
    if not cleaned:
        return parsed

    if cleaned.startswith("{"):
        try:
            data = json.loads(cleaned)
            if isinstance(data, dict):
                for tok, meta in data.items():
                    if isinstance(meta, dict):
                        parsed[str(tok)] = {
                            "role": str(meta.get("role") or "accredited_reviewer"),
                            "name": str(meta.get("name") or ""),
                        }
                    else:
                        parsed[str(tok)] = {"role": str(meta), "name": ""}
                return parsed
        except json.JSONDecodeError:
            return parsed

    for entry in cleaned.split(","):
        parts = [p.strip() for p in entry.split(":")]
        if parts and parts[0]:
            token = parts[0]
            role = parts[1] if len(parts) > 1 and parts[1] else "accredited_reviewer"
            name = parts[2] if len(parts) > 2 else ""
            parsed[token] = {"role": role, "name": name}
    return parsed


def authenticate_reviewer_token(x_reviewer_key: Optional[str]) -> Dict[str, Any]:
    """
    Validates reviewer credentials in constant time.
    Supports per-reviewer RBAC tokens (`REVIEWER_TOKENS`) and legacy shared `REVIEWER_API_KEY`.
    """
    presented = (x_reviewer_key or "").strip()
    token_map = _parse_reviewer_tokens(settings.REVIEWER_TOKENS)

    if presented and token_map:
        for token, identity in token_map.items():
            if secrets.compare_digest(presented, token):
                return {
                    "role": identity["role"],
                    "name": identity.get("name") or None,
                    "auth_mode": "token_rbac",
                }

    expected = (settings.REVIEWER_API_KEY or "").strip()
    if not expected and not token_map:
        if (settings.ENVIRONMENT or "").strip().lower() == "production":
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Reviewer authentication is not configured in production.",
            )
        return {"role": "open_dev", "name": None, "auth_mode": "open_dev"}

    if presented and expected and secrets.compare_digest(presented, expected):
        return {"role": "accredited_reviewer", "name": None, "auth_mode": "shared_key"}

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or missing X-Reviewer-Key. Accredited observer authorization required.",
    )


async def verify_reviewer_key(
    x_reviewer_key: str = Header(
        default="",
        alias="X-Reviewer-Key",
        description="Accredited fact-checker / observer access key",
    )
) -> str:
    """
    Protects Human-in-the-Loop adjudication endpoints from unauthenticated tampering.
    Returns the authenticated reviewer role string.
    """
    identity = authenticate_reviewer_token(x_reviewer_key)
    return identity["role"]


async def get_verified_reviewer(
    x_reviewer_key: str = Header(
        default="",
        alias="X-Reviewer-Key",
        description="Accredited fact-checker / observer access key or RBAC token",
    )
) -> Dict[str, Any]:
    """Returns full verified reviewer identity (role, optional name, auth_mode)."""
    return authenticate_reviewer_token(x_reviewer_key)
