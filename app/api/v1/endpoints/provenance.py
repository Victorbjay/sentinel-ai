import json
from typing import Any, Dict
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from app.core.config import settings
from app.core.limiter import limiter
from app.core.security import get_verified_reviewer
from app.schemas.provenance import ProvenanceSignRequest, ProvenanceVerifyRequest
from app.services.provenance import create_provenance_manifest, verify_provenance_manifest

router = APIRouter()


@router.post("/sign")
@limiter.limit(settings.RATE_LIMIT_INGEST)
async def sign_official_communication(
    request: Request,
    payload: ProvenanceSignRequest,
    reviewer: Dict[str, Any] = Depends(get_verified_reviewer),
) -> Dict[str, Any]:
    """
    Track 1C Content Provenance: signs an official advisory or verified fact-check
    with a C2PA-inspired SHA-256 + HMAC provenance manifest (accredited reviewers only).
    """
    manifest = create_provenance_manifest(
        content=payload.text,
        publisher=payload.publisher,
        asset_type="text/plain",
        title=payload.title,
        source_url=payload.source_url,
        extra_assertions=[
            {
                "label": "sentinel.signer",
                "data": {
                    "reviewer_role": reviewer["role"],
                    "reviewer_name": reviewer.get("name") or "accredited_key_holder",
                },
            }
        ],
    )
    return {
        "status": "signed",
        "manifest": manifest,
    }


@router.post("/verify")
@limiter.limit(settings.RATE_LIMIT_DEFAULT)
async def verify_text_provenance(
    request: Request,
    payload: ProvenanceVerifyRequest,
) -> Dict[str, Any]:
    """
    Track 1C Content Provenance: verifies whether a communication matches its
    attached provenance manifest without tampering.
    """
    return verify_provenance_manifest(payload.text, payload.manifest)


@router.post("/verify-file")
@limiter.limit(settings.RATE_LIMIT_INGEST)
async def verify_file_provenance(
    request: Request,
    file: UploadFile = File(...),
    manifest_json: str = Form(...),
) -> Dict[str, Any]:
    """
    Track 1C Content Provenance: verifies uploaded image/document bytes against
    a JSON provenance manifest.
    """
    contents = await file.read()
    if len(contents) > 5 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="File exceeds 5 MB limit.")
    try:
        manifest = json.loads(manifest_json)
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail=f"Invalid manifest JSON: {exc}")
    if not isinstance(manifest, dict):
        raise HTTPException(status_code=400, detail="Manifest JSON must be an object.")
    return verify_provenance_manifest(contents, manifest)
