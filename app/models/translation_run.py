import uuid
from datetime import datetime, timezone
from typing import TYPE_CHECKING
from sqlalchemy import BigInteger, Boolean, ForeignKey, JSON, String, Text, DateTime
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.models.base import Base

if TYPE_CHECKING:
    from app.models.project import Project
    from app.models.translation_job import TranslationJob
    from app.models.translation_chunk import TranslationChunk


class TranslationRun(Base):
    __tablename__ = "translation_runs"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    job_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("translation_jobs.id", ondelete="SET NULL"), nullable=True, index=True
    )

    type: Mapped[str] = mapped_column(
        String(50), nullable=False, index=True
    )  # "INITIAL", "RESUME", "RETRY", "RETRANSLATE"
    status: Mapped[str] = mapped_column(
        String(50), default="QUEUED", nullable=False, index=True
    )  # "QUEUED", "RUNNING", "COMPLETED", "FAILED", "CANCELLED"

    model: Mapped[str | None] = mapped_column(String(100), nullable=True)
    provider: Mapped[str | None] = mapped_column(String(50), nullable=True)

    ignore_tm: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    use_glossary: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    use_previous_as_input: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    custom_instructions: Mapped[str | None] = mapped_column(Text, nullable=True)

    selected_chapter_ids: Mapped[list | None] = mapped_column(JSON, nullable=True)

    input_tokens: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    output_tokens: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    cached_tokens: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    project: Mapped["Project"] = relationship("Project", back_populates="runs")
    job: Mapped["TranslationJob | None"] = relationship("TranslationJob", foreign_keys=[job_id])
    chunks: Mapped[list["TranslationChunk"]] = relationship("TranslationChunk", back_populates="run")

