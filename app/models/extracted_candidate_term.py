import uuid
from datetime import datetime, timezone
from typing import TYPE_CHECKING
from sqlalchemy import Float, ForeignKey, JSON, String, Text, DateTime
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.models.base import Base

if TYPE_CHECKING:
    from app.models.extraction_run import ExtractionRun
    from app.models.project import Project


class ExtractedCandidateTerm(Base):
    __tablename__ = "extracted_candidate_terms"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    extraction_run_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("extraction_runs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    term_type: Mapped[str] = mapped_column(String(50), nullable=False, index=True)  # 'GLOSSARY' or 'CHARACTER'
    source_term: Mapped[str] = mapped_column(String(500), nullable=False)
    suggested_translation: Mapped[str] = mapped_column(String(500), nullable=False)
    category: Mapped[str | None] = mapped_column(String(100), nullable=True)  # 'honorific', 'place', 'item', etc.
    confidence: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    context: Mapped[str | None] = mapped_column(Text, nullable=True)
    character_metadata: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    status: Mapped[str] = mapped_column(String(50), default="PENDING_REVIEW", nullable=False, index=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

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

    run: Mapped["ExtractionRun"] = relationship("ExtractionRun", back_populates="candidates")
    project: Mapped["Project"] = relationship("Project")
