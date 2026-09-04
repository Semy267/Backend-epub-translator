import uuid
from datetime import datetime
from pydantic import BaseModel, ConfigDict


class ChapterResponse(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    order: int
    title: str | None = None
    source_identifier: str
    status: str = "PENDING"
    input_tokens: int = 0
    cached_input_tokens: int = 0
    output_tokens: int = 0
    started_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)



class ChapterPreviewResponse(BaseModel):
    chapter_id: uuid.UUID
    title: str | None = None
    original_html: str | None = None
    translated_html: str | None = None
    translation_available: bool = False
