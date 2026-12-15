import uuid
from typing import Literal
from pydantic import BaseModel, Field


class ChunkRetranslateRequest(BaseModel):
    note: str | None = Field(default=None, max_length=500)


class ChunkRetranslateResponse(BaseModel):
    chunk_id: uuid.UUID
    previous_text: str | None = None
    revised_text: str
    revision_number: int
    comment: str | None = None


class SearchHit(BaseModel):
    chapter_id: uuid.UUID
    chapter_order: int
    chapter_title: str | None = None
    chunk_id: uuid.UUID
    chunk_index: int
    source_snippet: str
    translated_snippet: str | None = None
    matched_in: Literal["source", "translated", "both"]


class SearchResponse(BaseModel):
    query: str
    total: int
    hits: list[SearchHit]


class TermReplaceRequest(BaseModel):
    find_text: str = Field(min_length=1, max_length=300)
    replace_text: str = Field(max_length=300)
    chapter_id: uuid.UUID | None = None
    chunk_id: uuid.UUID | None = None
    case_sensitive: bool = False


class TermReplaceResponse(BaseModel):
    updated_chunks: int
    total_replacements: int


class BookmarkItem(BaseModel):
    id: str
    chapter_id: str
    chapter_title: str | None = None
    chunk_index: int
    snippet: str = ""
    note: str | None = None
    created_at: str


class ReaderPreferences(BaseModel):
    mode: Literal["translated", "bilingual", "interleaved", "original"] = "translated"
    theme: Literal["light", "sepia", "dark", "night"] = "sepia"
    fontFamily: Literal["serif", "sans", "mono"] = "serif"
    fontSize: int = Field(default=18, ge=12, le=32)
    lineHeight: float = Field(default=1.8, ge=1.2, le=2.6)
    maxWidth: Literal["narrow", "medium", "wide"] = "medium"
    textAlign: Literal["left", "justify"] = "left"
    highlightGlossary: bool = True


class ReaderStatePayload(BaseModel):
    read_status: Literal["UNREAD", "READING", "FINISHED"] = "UNREAD"
    last_chapter_id: str | None = None
    last_chunk_index: int | None = None
    bookmarks: list[BookmarkItem] = Field(default_factory=list)
    preferences: ReaderPreferences = Field(default_factory=ReaderPreferences)
