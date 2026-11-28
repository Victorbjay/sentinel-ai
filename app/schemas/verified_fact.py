from pydantic import BaseModel, ConfigDict, Field
from datetime import datetime
from typing import Optional, List


class VerifiedFactBase(BaseModel):
    topic: str = Field(..., min_length=2, max_length=128)
    claim_summary: str = Field(..., min_length=3, max_length=255)
    official_fact: str = Field(..., min_length=5, max_length=4000)
    official_source: str = Field(..., min_length=2, max_length=255)
    source_url: Optional[str] = Field(default=None, max_length=512)


class VerifiedFactCreate(VerifiedFactBase):
    embedding: Optional[List[float]] = None


class VerifiedFactRead(VerifiedFactBase):
    id: int
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class FactSearchQuery(BaseModel):
    query_text: str = Field(..., min_length=2, max_length=500)
    top_k: int = Field(default=3, ge=1, le=20)
    topic_filter: Optional[str] = Field(default=None, max_length=128)
