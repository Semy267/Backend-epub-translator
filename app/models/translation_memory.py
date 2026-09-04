import uuid
from datetime import datetime, timezone
from typing import TYPE_CHECKING
from sqlalchemy import JSON, ForeignKey, Integer, String, Text, DateTime, Index, text
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.models.base import Base

if TYPE_CHECKING:
    from app.models.project import Project


class TranslationMemory(Base):
    __tablename__ = "translation_memory"
    __table_args__ = (
        Index(
            "idx_tm_project_lookup",
            "project_id",
            "source_language",
            "target_language",
            "source_hash",
            unique=True,
            postgresql_where=text("project_id IS NOT NULL"),
            sqlite_where=text("project_id IS NOT NULL"),
        ),
        Index(
            "idx_tm_global_lookup",
            "source_language",
            "target_language",
            "source_hash",
            unique=True,
            postgresql_where=text("project_id IS NULL"),
            sqlite_where=text("project_id IS NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=True
    )

    source_language: Mapped[str] = mapped_column(String(50), nullable=False)
    target_language: Mapped[str] = mapped_column(String(50), nullable=False)
    source_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    source_text: Mapped[str] = mapped_column(Text, nullable=False)
    translated_text: Mapped[str] = mapped_column(Text, nullable=False)
    use_count: Mapped[int] = mapped_column(Integer, default=1, nullable=False)

    # Phase 5: Semantic Vector Translation Memory
    embedding_json: Mapped[list | None] = mapped_column(JSON, nullable=True)
    try:
        from pgvector.sqlalchemy import Vector
        embedding = mapped_column(Vector(1536), nullable=True)
    except Exception:
        embedding = None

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

    project: Mapped["Project | None"] = relationship("Project", back_populates="translation_memories")
