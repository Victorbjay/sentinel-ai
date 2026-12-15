from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from typing import Any, Dict, List
from app.core.config import settings
from app.core.database import get_db
from app.core.limiter import limiter
from app.core.security import get_verified_reviewer
from app.models.claim import Claim
from app.models.review import HumanReviewAudit
from app.schemas.review import HumanReviewCreate, HumanReviewRead

router = APIRouter()


@router.post("/", response_model=HumanReviewRead, status_code=201)
@limiter.limit(settings.RATE_LIMIT_DEFAULT)
async def submit_human_review(
    request: Request,
    payload: HumanReviewCreate,
    db: AsyncSession = Depends(get_db),
    reviewer: Dict[str, Any] = Depends(get_verified_reviewer),
):
    """
    Submits a human-in-the-loop adjudication on a flagged claim.
    Updates claim status and records an immutable audit log bound to verified RBAC identity.
    """
    claim = await db.get(Claim, payload.claim_id)
    if not claim:
        raise HTTPException(status_code=404, detail="Claim not found")

    prev_status = claim.status
    claim.status = payload.verdict

    # Enforce verified RBAC identity when using named tokens; retain form display role for legacy shared key
    effective_name = reviewer["name"] if reviewer.get("name") else payload.reviewer_name
    effective_role = (
        reviewer["role"]
        if reviewer.get("auth_mode") == "token_rbac"
        else payload.reviewer_role
    )

    prev_val = prev_status.value if hasattr(prev_status, "value") else str(prev_status)
    new_val = payload.verdict.value if hasattr(payload.verdict, "value") else str(payload.verdict)
    raw_action = (payload.action_taken or "reviewed_and_adjudicated").strip() or "reviewed_and_adjudicated"
    if "->" not in raw_action:
        recorded_action = f"{prev_val}->{new_val}:{raw_action}"[:128]
    else:
        recorded_action = raw_action[:128]

    audit = HumanReviewAudit(
        claim_id=payload.claim_id,
        reviewer_name=effective_name,
        reviewer_role=effective_role,
        verdict=new_val,
        rationale=payload.rationale,
        action_taken=recorded_action,
    )
    db.add(audit)
    await db.flush()
    await db.refresh(audit)
    return audit


@router.get("/claim/{claim_id}", response_model=List[HumanReviewRead])
async def get_reviews_for_claim(claim_id: int, db: AsyncSession = Depends(get_db)):
    """Retrieves all human review audit records for a specific claim."""
    query = (
        select(HumanReviewAudit)
        .filter(HumanReviewAudit.claim_id == claim_id)
        .order_by(HumanReviewAudit.created_at.desc())
    )
    result = await db.scalars(query)
    return result.all()
