import uuid
from datetime import datetime
from pydantic import BaseModel, ConfigDict


class ChapterResponse(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    order: int
    title: str | None = None
    source_identifier: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ChapterPreviewResponse(BaseModel):
    chapter_id: uuid.UUID
    title: str | None = None
    original_html: str | None = None
    translated_html: str | None = None
    translation_available: bool = False
