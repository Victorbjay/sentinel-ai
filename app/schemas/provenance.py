from pydantic import BaseModel, ConfigDict, Field
from typing import Any, Dict, Optional


class ProvenanceSignRequest(BaseModel):
    """Sently AI Track 1C request to sign an official electoral statement."""

    text: str = Field(..., min_length=5, max_length=5000)
    publisher: str = Field(..., min_length=2, max_length=120)
    title: Optional[str] = Field(default=None, max_length=200)
    source_url: Optional[str] = Field(default=None, max_length=500)


class ProvenanceVerifyRequest(BaseModel):
    """Sently AI Track 1C request to verify text against a provenance manifest."""

    text: str = Field(..., min_length=1, max_length=5000)
    manifest: Dict[str, Any]


class ProvenanceSignResponse(BaseModel):
    """Sently AI Track 1C response containing the signed C2PA-lite manifest."""

    status: str = "signed"
    manifest: Dict[str, Any]


class ProvenanceVerifyResponse(BaseModel):
    """Sently AI Track 1C verification outcome payload."""

    verified: bool
    status: str
    reason: str
    computed_sha256: str
    hash_matches: Optional[bool] = None
    expected_sha256: Optional[str] = None
    manifest_id: Optional[str] = None
    publisher: Optional[str] = None
    issued_at: Optional[str] = None

    model_config = ConfigDict(extra="allow")
