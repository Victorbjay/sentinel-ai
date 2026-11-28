from pydantic import BaseModel, ConfigDict, Field
from datetime import datetime
from typing import Optional, List, Dict, Any
from app.models.claim import ClaimStatus, ClaimLanguage


class ClaimBase(BaseModel):
    raw_text: str = Field(..., min_length=5, max_length=2000)
    source_platform: Optional[str] = Field(default="web_news", max_length=64)
    author_anonymized_id: Optional[str] = Field(default=None, max_length=128)
    spread_score: int = Field(default=0, ge=0, le=100)
    synthetic_media_attached: bool = False


class ClaimCreate(ClaimBase):
    pass


class ClaimRead(ClaimBase):
    id: int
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
    narrative_title: Optional[str] = None
    is_new_cluster: Optional[bool] = None
    matched_facts: List[dict] = []
    explanation: Optional[Dict[str, Any]] = None
    recommended_action: str = "Awaiting verification from accredited observers."
