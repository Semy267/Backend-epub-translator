import uuid
from datetime import datetime
from pydantic import BaseModel, ConfigDict


class ProjectBase(BaseModel):
    name: str
    description: str | None = None
    source_language: str = "English"
    target_language: str = "Indonesian"
    submit_kind: str = "REPLACE"
    custom_instructions: str | None = None
    story_context: str | None = None
    translate_illustrations: bool = False
    llm_provider: str | None = None
    llm_model: str | None = None
    api_base_url: str | None = None


class ProjectCreate(ProjectBase):
    api_key: str | None = None


class ProjectUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    source_language: str | None = None
    target_language: str | None = None
    submit_kind: str | None = None
    custom_instructions: str | None = None
    story_context: str | None = None
    translate_illustrations: bool = False
    llm_provider: str | None = None
    llm_model: str | None = None
    api_key: str | None = None
    api_base_url: str | None = None


class ProjectResponse(ProjectBase):
    id: uuid.UUID
    user_id: uuid.UUID | None = None
    status: str
    original_filename: str | None = None
    source_file_path: str | None = None
    output_file_path: str | None = None
    cache_dir_path: str | None = None
    cover_image_path: str | None = None
    has_cover: bool = False
    epub_metadata: dict | None = None
    has_custom_api_key: bool = False
    masked_api_key: str | None = None
    is_guest: bool | None = False
    expires_at: datetime | None = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)
