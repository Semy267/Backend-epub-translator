import uuid
from datetime import datetime, timezone
from typing import TYPE_CHECKING
from sqlalchemy import Boolean, ForeignKey, Integer, String, Text, DateTime, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.models.base import Base

if TYPE_CHECKING:
    from app.models.project import Project
    from app.models.chapter import Chapter
    from app.models.translation_job import TranslationJob
    from app.models.chunk_revision import ChunkRevision
    from app.models.translation_run import TranslationRun


class TranslationChunk(Base):
    __tablename__ = "translation_chunks"
    __table_args__ = (
        UniqueConstraint("project_id", "chapter_id", "chunk_index", name="idx_chunks_identity"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    chapter_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("chapters.id", ondelete="CASCADE"), nullable=False
    )
    job_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("translation_jobs.id", ondelete="SET NULL"), nullable=True
    )
    translation_run_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("translation_runs.id", ondelete="SET NULL"), nullable=True, index=True
    )


    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    source_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    source_text: Mapped[str] = mapped_column(Text, nullable=False)
    translated_text: Mapped[str | None] = mapped_column(Text, nullable=True)

    status: Mapped[str] = mapped_column(String(50), default="PENDING", nullable=False, index=True)
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    input_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    cached_input_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    tm_hit: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    
    # Phase 3.3 Integrity Gate & Refusal Safety
    quality_status: Mapped[str] = mapped_column(String(50), default="PASS", nullable=False, index=True)
    quality_issues: Mapped[list | dict | None] = mapped_column(Text, nullable=True)  # JSON-serializable issues
    raw_response: Mapped[str | None] = mapped_column(Text, nullable=True)
    failure_reason: Mapped[str | None] = mapped_column(String(100), nullable=True)

    # Phase 4.1 Post-Editing & Revisions
    has_revisions: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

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

    project: Mapped["Project"] = relationship("Project", back_populates="chunks")
    chapter: Mapped["Chapter"] = relationship("Chapter", back_populates="chunks")
    job: Mapped["TranslationJob | None"] = relationship("TranslationJob")
    run: Mapped["TranslationRun | None"] = relationship("TranslationRun", back_populates="chunks")
    revisions: Mapped[list["ChunkRevision"]] = relationship(
        "ChunkRevision", back_populates="chunk", cascade="all, delete-orphan", order_by="ChunkRevision.revision_number"
    )
