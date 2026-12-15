import uuid
from datetime import datetime, timezone
from typing import TYPE_CHECKING
from sqlalchemy import JSON, Boolean, ForeignKey, String, Text, DateTime
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.models.base import Base

if TYPE_CHECKING:
    from app.models.user import User
    from app.models.chapter import Chapter
    from app.models.translation_job import TranslationJob
    from app.models.glossary_entry import GlossaryEntry
    from app.models.translation_chunk import TranslationChunk
    from app.models.translation_memory import TranslationMemory
    from app.models.translation_run import TranslationRun


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_language: Mapped[str] = mapped_column(String(50), default="English", nullable=False)
    target_language: Mapped[str] = mapped_column(String(50), default="Indonesian", nullable=False)
    status: Mapped[str] = mapped_column(String(50), default="DRAFT", nullable=False)
    submit_kind: Mapped[str] = mapped_column(String(50), default="REPLACE", nullable=False)
    custom_instructions: Mapped[str | None] = mapped_column(Text, nullable=True)
    story_context: Mapped[str | None] = mapped_column(Text, nullable=True)
    original_filename: Mapped[str | None] = mapped_column(String(500), nullable=True)
    source_file_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    output_file_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    cache_dir_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    cover_image_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    epub_metadata: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    global_tm_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    translate_illustrations: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    # Phase 3.4 Multi-Provider & BYOK
    llm_provider: Mapped[str | None] = mapped_column(String(50), nullable=True)
    llm_model: Mapped[str | None] = mapped_column(String(100), nullable=True)
    encrypted_api_key: Mapped[str | None] = mapped_column(Text, nullable=True)
    api_base_url: Mapped[str | None] = mapped_column(String(500), nullable=True)

    # Superadmin vs Guest Demo
    is_guest: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    user: Mapped["User | None"] = relationship("User", back_populates="projects")
    chapters: Mapped[list["Chapter"]] = relationship(
        "Chapter", back_populates="project", cascade="all, delete-orphan", passive_deletes=True
    )
    jobs: Mapped[list["TranslationJob"]] = relationship(
        "TranslationJob", back_populates="project", cascade="all, delete-orphan", passive_deletes=True
    )
    glossary_entries: Mapped[list["GlossaryEntry"]] = relationship(
        "GlossaryEntry", back_populates="project", cascade="all, delete-orphan", passive_deletes=True
    )
    chunks: Mapped[list["TranslationChunk"]] = relationship(
        "TranslationChunk", back_populates="project", cascade="all, delete-orphan", passive_deletes=True
    )
    translation_memories: Mapped[list["TranslationMemory"]] = relationship(
        "TranslationMemory", back_populates="project", cascade="all, delete-orphan", passive_deletes=True
    )
    runs: Mapped[list["TranslationRun"]] = relationship(
        "TranslationRun", back_populates="project", cascade="all, delete-orphan", passive_deletes=True
    )

