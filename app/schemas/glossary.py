import uuid
from datetime import datetime
from pydantic import BaseModel, ConfigDict


class GlossaryBase(BaseModel):
    source_term: str
    target_term: str
    description: str | None = None
    enabled: bool = True


class GlossaryCreate(GlossaryBase):
    pass


class GlossaryUpdate(BaseModel):
    source_term: str | None = None
    target_term: str | None = None
    description: str | None = None
    enabled: bool | None = None


class GlossaryResponse(GlossaryBase):
    id: uuid.UUID
    project_id: uuid.UUID
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)
