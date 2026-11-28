from pydantic import BaseModel, Field
from typing import Any, Dict, Optional


class ProvenanceSignRequest(BaseModel):
    text: str = Field(..., min_length=5, max_length=5000)
    publisher: str = Field(..., min_length=2, max_length=120)
    title: Optional[str] = Field(default=None, max_length=200)
    source_url: Optional[str] = Field(default=None, max_length=500)


class ProvenanceVerifyRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=5000)
    manifest: Dict[str, Any]
