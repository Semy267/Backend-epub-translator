import uuid
from datetime import datetime
from typing import Any
from pydantic import BaseModel, ConfigDict, Field


class ExtractionCreateRequest(BaseModel):
    sample_budget_tokens: int = Field(default=4000, ge=500, le=20000, description="Token budget for sample analysis")


class ExtractionRunResponse(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    status: str
    model: str
    sample_budget_tokens: int
    input_tokens: int
    output_tokens: int
    error_message: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class CandidateTermResponse(BaseModel):
    id: uuid.UUID
    extraction_run_id: uuid.UUID
    project_id: uuid.UUID
    term_type: str
    source_term: str
    suggested_translation: str
    category: str | None = None
    confidence: float
    context: str | None = None
    character_metadata: dict[str, Any] | None = None
    status: str
    notes: str | None = None
    reviewed_at: datetime | None = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class CandidateReviewRequest(BaseModel):
    action: str = Field(description="'ACCEPT', 'REJECT', or 'EDIT'")
    edited_source_term: str | None = None
    edited_suggested_translation: str | None = None
    edited_notes: str | None = None
    accept_after_edit: bool = True
