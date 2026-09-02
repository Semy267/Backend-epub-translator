import hashlib
import unicodedata
from uuid import UUID
from sqlalchemy.orm import Session
from sqlalchemy.dialects.postgresql import insert
from app.models.translation_memory import TranslationMemory


def normalize_source(text: str) -> str:
    """
    Normalize source text before hashing.
    Conservative: Unicode NFC, CRLF -> LF, rstrip lines, strip outer.
    Do NOT collapse internal whitespace — formatting matters in EPUB.
    """
    if not text:
        return ""
    text = unicodedata.normalize("NFC", text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = "\n".join(line.rstrip() for line in text.split("\n"))
    return text.strip()


def compute_source_hash(text: str) -> str:
    """Compute SHA-256 hex digest of normalized source text."""
    normalized = normalize_source(text)
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


class TMService:
    def lookup(
        self,
        session: Session,
        project_id: UUID,
        source_language: str,
        target_language: str,
        source_text: str,
        global_tm_enabled: bool = False,
    ) -> str | None:
        """
        Lookup translation in TM following strict hierarchy:
        1. Project-specific TM (project_id = X)
        2. Global TM (project_id IS NULL, only if global_tm_enabled = True)
        """
        source_hash = compute_source_hash(source_text)
        if not source_hash:
            return None

        # Level 1: Project TM
        entry = (
            session.query(TranslationMemory)
            .filter(
                TranslationMemory.project_id == project_id,
                TranslationMemory.source_language == source_language,
                TranslationMemory.target_language == target_language,
                TranslationMemory.source_hash == source_hash,
            )
            .first()
        )
        if entry:
            entry.use_count += 1
            session.commit()
            return entry.translated_text

        # Level 2: Global TM
        if global_tm_enabled:
            entry = (
                session.query(TranslationMemory)
                .filter(
                    TranslationMemory.project_id.is_(None),
                    TranslationMemory.source_language == source_language,
                    TranslationMemory.target_language == target_language,
                    TranslationMemory.source_hash == source_hash,
                )
                .first()
            )
            if entry:
                entry.use_count += 1
                session.commit()
                return entry.translated_text

        return None

    def save(
        self,
        session: Session,
        project_id: UUID | None,
        source_language: str,
        target_language: str,
        source_text: str,
        translated_text: str,
    ) -> None:
        """
        Save or update a TM entry using database-level ON CONFLICT upsert.
        Uses partial unique indexes idx_tm_project_lookup / idx_tm_global_lookup.
        """
        source_hash = compute_source_hash(source_text)
        if not source_hash or not translated_text:
            return

        stmt = insert(TranslationMemory).values(
            project_id=project_id,
            source_language=source_language,
            target_language=target_language,
            source_hash=source_hash,
            source_text=source_text,
            translated_text=translated_text,
            use_count=1,
        )

        if project_id is not None:
            stmt = stmt.on_conflict_do_update(
                index_elements=["project_id", "source_language", "target_language", "source_hash"],
                index_where=(TranslationMemory.project_id.is_not(None)),
                set_={
                    "translated_text": stmt.excluded.translated_text,
                    "use_count": TranslationMemory.use_count + 1,
                },
            )
        else:
            stmt = stmt.on_conflict_do_update(
                index_elements=["source_language", "target_language", "source_hash"],
                index_where=(TranslationMemory.project_id.is_(None)),
                set_={
                    "translated_text": stmt.excluded.translated_text,
                    "use_count": TranslationMemory.use_count + 1,
                },
            )

        session.execute(stmt)
        session.commit()
