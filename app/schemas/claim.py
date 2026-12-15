from pydantic import BaseModel, ConfigDict, Field, field_validator
from datetime import datetime
from typing import Optional, List, Dict, Any
from app.models.claim import ClaimStatus, ClaimLanguage


class ClaimBase(BaseModel):
    """Base electoral claim fields for Sently AI Track 1A triage."""

    raw_text: str = Field(..., min_length=5, max_length=2000)
    source_platform: Optional[str] = Field(default="web_news", max_length=64)
    author_anonymized_id: Optional[str] = Field(default=None, max_length=128)
    spread_score: int = Field(default=0, ge=0, le=100)
    synthetic_media_attached: bool = False


class ClaimCreate(ClaimBase):
    """Incoming electoral claim submission schema for Sently AI."""

    @field_validator("raw_text")
    @classmethod
    def validate_non_blank_raw_text(cls, value: str) -> str:
        stripped = value.strip()
        if len(stripped) < 5:
            raise ValueError("Claim text must contain at least 5 non-whitespace characters.")
        return stripped


class ClaimRead(ClaimBase):
    """Persisted claim representation returned by Sently AI list/detail endpoints."""

    id: int
    raw_text: str
    cleaned_text: str
    language: ClaimLanguage
    status: ClaimStatus
    risk_score: float
    triage_priority: float = 0.0
    cluster_id: Optional[int] = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ClaimWithVerification(ClaimRead):
    """Claim with Sently AI Track 1B clustering, RAG matches, and HITL explanation."""

    narrative_title: Optional[str] = None
    is_new_cluster: Optional[bool] = None
    matched_facts: List[Dict[str, Any]] = Field(default_factory=list)
    explanation: Optional[Dict[str, Any]] = None
    recommended_action: str = "Awaiting verification from accredited observers."


class MediaScreeningMetadata(BaseModel):
    """Track 1D deterministic image inspection metadata for Sently AI."""

    filename: str
    size_bytes: int
    sha256: str
    sha256_prefix: str
    format: str
    mime_type: str
    dimensions: Optional[str] = None
    has_exif: bool
    has_gps_metadata: bool = False
    software_tag: Optional[str] = None
    exif_summary: List[str] = Field(default_factory=list)
    perceptual_hash: str = ""
    ai_markers: List[str] = Field(default_factory=list)
    ela_summary: Optional[Dict[str, float]] = None

    model_config = ConfigDict(extra="allow")


class MediaScreeningResponse(BaseModel):
    """Track 1D & 1C advisory media screening payload returned by Sently AI."""

    metadata: MediaScreeningMetadata
    provenance: Dict[str, Any]
    automated_cues: List[str] = Field(default_factory=list)
    vision_summary: str
    verification_checklist: List[str] = Field(default_factory=list)
    guardrail_notice: str
