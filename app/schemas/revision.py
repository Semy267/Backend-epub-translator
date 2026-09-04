import uuid
from datetime import datetime
from pydantic import BaseModel, ConfigDict


class ChunkRevisionCreate(BaseModel):
    revised_text: str
    comment: str | None = None


class ChunkRevisionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID
    chapter_id: uuid.UUID
    chunk_id: uuid.UUID
    revision_number: int
    previous_text: str | None = None
    revised_text: str
    editor_type: str
    editor_id: uuid.UUID | None = None
    comment: str | None = None
    created_at: datetime


class ChunkDetailResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID
    chapter_id: uuid.UUID
    chunk_index: int
    source_text: str
    translated_text: str | None = None
    active_text: str
    status: str
    quality_status: str
    quality_issues: str | list | dict | None = None
    has_revisions: bool = False
    latest_revision_number: int = 0
    created_at: datetime
    updated_at: datetime
