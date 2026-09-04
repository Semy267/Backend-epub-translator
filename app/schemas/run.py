import uuid
from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field


class RetranslateChaptersRequest(BaseModel):
    chapter_ids: list[uuid.UUID] = Field(..., min_length=1, description="List of chapter UUIDs to re-translate")
    ignore_tm: bool = Field(True, description="Whether to bypass Translation Memory cache for fresh translations")
    use_glossary: bool = Field(True, description="Whether to apply glossary terminology constraints")
    use_previous_as_input: bool = Field(False, description="Provide previous translation to LLM for iterative refinement")
    custom_instructions: str | None = Field(None, description="Optional custom prompt instructions for this run")


class RetryFailedChaptersRequest(BaseModel):
    chapter_ids: list[uuid.UUID] | None = Field(None, description="Optional list of specific failed chapters to retry; if empty, retries all failed/refused chapters")
    ignore_tm: bool = Field(False, description="Whether to bypass Translation Memory cache")
    use_glossary: bool = Field(True, description="Whether to apply glossary terminology constraints")


class TranslationRunResponse(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    job_id: uuid.UUID | None = None
    type: str
    status: str
    model: str | None = None
    provider: str | None = None
    ignore_tm: bool
    use_glossary: bool
    use_previous_as_input: bool
    custom_instructions: str | None = None
    selected_chapter_ids: list | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    cached_tokens: int = 0
    created_at: datetime
    completed_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True)
