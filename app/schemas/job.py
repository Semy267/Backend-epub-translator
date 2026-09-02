import uuid
from datetime import datetime
from pydantic import BaseModel, ConfigDict


class JobResponse(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    celery_task_id: str | None = None
    status: str
    progress: float
    current_stage: str | None = None
    input_tokens: int
    output_tokens: int
    cached_tokens: int
    error_message: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)
