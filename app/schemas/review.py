from pydantic import BaseModel, ConfigDict, Field, field_validator
from datetime import datetime
from app.models.claim import ClaimStatus


class HumanReviewCreate(BaseModel):
    """Human-in-the-Loop adjudication request schema for Sently AI."""

    claim_id: int = Field(..., ge=1)
    reviewer_name: str = Field(..., min_length=2, max_length=128)
    reviewer_role: str = Field(default="Accredited Fact-Checker", max_length=128)
    verdict: ClaimStatus
    rationale: str = Field(..., min_length=6, max_length=2000)
    action_taken: str = Field(default="reviewed_and_adjudicated", max_length=128)

    @field_validator("reviewer_name")
    @classmethod
    def validate_reviewer_name(cls, value: str) -> str:
        stripped = value.strip()
        if len(stripped) < 2:
            raise ValueError("reviewer_name must contain at least 2 non-whitespace characters.")
        return stripped

    @field_validator("rationale")
    @classmethod
    def validate_rationale(cls, value: str) -> str:
        stripped = value.strip()
        if len(stripped) < 6:
            raise ValueError("rationale must contain at least 6 non-whitespace characters.")
        return stripped

    @field_validator("reviewer_role", "action_taken")
    @classmethod
    def strip_optional_labels(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Field cannot be blank or whitespace-only.")
        return stripped


class HumanReviewRead(BaseModel):
    """Immutable human review audit entry returned by Sently AI."""

    id: int
    claim_id: int
    reviewer_name: str
    reviewer_role: str
    verdict: str
    rationale: str
    action_taken: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
