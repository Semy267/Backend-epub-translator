import uuid
from datetime import datetime, timezone
from typing import TYPE_CHECKING
from sqlalchemy import ForeignKey, Integer, String, Text, DateTime
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.models.base import Base

if TYPE_CHECKING:
    from app.models.project import Project
    from app.models.chapter import Chapter
    from app.models.translation_chunk import TranslationChunk
    from app.models.translation_run import TranslationRun


class ChunkRevision(Base):
    __tablename__ = "chunk_revisions"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    chapter_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("chapters.id", ondelete="CASCADE"), nullable=False, index=True
    )
    chunk_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("translation_chunks.id", ondelete="CASCADE"), nullable=False, index=True
    )
    run_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("translation_runs.id", ondelete="SET NULL"), nullable=True, index=True
    )

    revision_number: Mapped[int] = mapped_column(Integer, nullable=False)
    previous_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    revised_text: Mapped[str] = mapped_column(Text, nullable=False)
    editor_type: Mapped[str] = mapped_column(String(50), default="USER", nullable=False)
    editor_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    project: Mapped["Project"] = relationship("Project")
    chapter: Mapped["Chapter"] = relationship("Chapter")
    chunk: Mapped["TranslationChunk"] = relationship("TranslationChunk", back_populates="revisions")
    run: Mapped["TranslationRun | None"] = relationship("TranslationRun")

