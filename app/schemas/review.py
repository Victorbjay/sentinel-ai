from pydantic import BaseModel, ConfigDict, Field
from datetime import datetime
from app.models.claim import ClaimStatus


class HumanReviewCreate(BaseModel):
    claim_id: int = Field(..., ge=1)
    reviewer_name: str = Field(..., min_length=2, max_length=128)
    reviewer_role: str = Field(default="Accredited Fact-Checker", max_length=128)
    verdict: ClaimStatus
    rationale: str = Field(..., min_length=6, max_length=2000)
    action_taken: str = Field(default="reviewed_and_adjudicated", max_length=128)


class HumanReviewRead(BaseModel):
    id: int
    claim_id: int
    reviewer_name: str
    reviewer_role: str
    verdict: str
    rationale: str
    action_taken: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
