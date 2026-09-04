import uuid
from datetime import datetime, timezone, timedelta
from sqlalchemy import select, update
from sqlalchemy.orm import Session
from sqlalchemy.dialects.postgresql import insert
from app.models.translation_chunk import TranslationChunk

CHUNK_LEASE_SECONDS = 300


class ChunkRepository:
    def get_by_identity(
        self, session: Session, project_id: uuid.UUID, chapter_id: uuid.UUID, chunk_index: int
    ) -> TranslationChunk | None:
        return session.execute(
            select(TranslationChunk).where(
                TranslationChunk.project_id == project_id,
                TranslationChunk.chapter_id == chapter_id,
                TranslationChunk.chunk_index == chunk_index,
            )
        ).scalar_one_or_none()

    def claim_chunk(
        self, session: Session, chunk_id: uuid.UUID, job_id: uuid.UUID, lease_seconds: int = CHUNK_LEASE_SECONDS
    ) -> bool:
        """
        Atomically claim a chunk.
        Claims chunks that are PENDING, FAILED, CONFLICT, or TRANSLATING with an expired lease.
        """
        now = datetime.now(timezone.utc)
        lease_time = now + timedelta(seconds=lease_seconds)
        stmt = (
            update(TranslationChunk)
            .execution_options(synchronize_session=False)
            .where(
                TranslationChunk.id == chunk_id,
                (TranslationChunk.status.in_(["PENDING", "FAILED", "CONFLICT"]))
                | (
                    (TranslationChunk.status == "TRANSLATING")
                    & (TranslationChunk.lease_until < now)
                ),
            )
            .values(
                status="TRANSLATING",
                job_id=job_id,
                lease_until=lease_time,
                updated_at=now,
            )
            .returning(TranslationChunk.id)
        )
        res = session.execute(stmt)
        claimed_ids = res.all()
        session.commit()
        return len(claimed_ids) == 1

    def renew_lease(self, session: Session, chunk_id: uuid.UUID, lease_seconds: int = CHUNK_LEASE_SECONDS) -> None:
        now = datetime.now(timezone.utc)
        lease_time = now + timedelta(seconds=lease_seconds)
        session.execute(
            update(TranslationChunk)
            .where(TranslationChunk.id == chunk_id)
            .values(lease_until=lease_time, updated_at=now)
        )
        session.commit()

    def upsert_chunk(
        self,
        session: Session,
        project_id: uuid.UUID,
        chapter_id: uuid.UUID,
        chunk_index: int,
        source_hash: str,
        source_text: str,
        translated_text: str | None,
        status: str,
        job_id: uuid.UUID | None = None,
        input_tokens: int = 0,
        cached_input_tokens: int = 0,
        output_tokens: int = 0,
        tm_hit: bool = False,
        quality_status: str = "PASS",
        quality_issues: list | dict | None = None,
        raw_response: str | None = None,
        failure_reason: str | None = None,
        translation_run_id: uuid.UUID | None = None,
        has_revisions: bool | None = None,
        force_update: bool = False,
    ) -> TranslationChunk:
        """
        Idempotent chunk upsert.
        Will never overwrite an already COMPLETED chunk unless force_update=True.
        """
        import json
        issues_json = json.dumps(quality_issues) if isinstance(quality_issues, (list, dict)) else quality_issues

        insert_values = {
            "project_id": project_id,
            "chapter_id": chapter_id,
            "chunk_index": chunk_index,
            "source_hash": source_hash,
            "source_text": source_text,
            "translated_text": translated_text,
            "status": status,
            "job_id": job_id,
            "translation_run_id": translation_run_id,
            "input_tokens": input_tokens,
            "cached_input_tokens": cached_input_tokens,
            "output_tokens": output_tokens,
            "tm_hit": tm_hit,
            "quality_status": quality_status,
            "quality_issues": issues_json,
            "raw_response": raw_response,
            "failure_reason": failure_reason,
            "lease_until": None if status in ("COMPLETED", "REFUSED") else datetime.now(timezone.utc) + timedelta(seconds=CHUNK_LEASE_SECONDS),
        }
        if has_revisions is not None:
            insert_values["has_revisions"] = has_revisions

        stmt = insert(TranslationChunk).values(**insert_values)

        update_dict = {
            "source_hash": stmt.excluded.source_hash,
            "source_text": stmt.excluded.source_text,
            "translated_text": stmt.excluded.translated_text,
            "status": stmt.excluded.status,
            "job_id": stmt.excluded.job_id,
            "translation_run_id": stmt.excluded.translation_run_id,
            "input_tokens": stmt.excluded.input_tokens,
            "cached_input_tokens": stmt.excluded.cached_input_tokens,
            "output_tokens": stmt.excluded.output_tokens,
            "tm_hit": stmt.excluded.tm_hit,
            "quality_status": stmt.excluded.quality_status,
            "quality_issues": stmt.excluded.quality_issues,
            "raw_response": stmt.excluded.raw_response,
            "failure_reason": stmt.excluded.failure_reason,
            "lease_until": None if status in ("COMPLETED", "REFUSED") else stmt.excluded.lease_until,
            "updated_at": datetime.now(timezone.utc),
        }
        if has_revisions is not None:
            update_dict["has_revisions"] = has_revisions

        stmt = stmt.on_conflict_do_update(
            index_elements=["project_id", "chapter_id", "chunk_index"],
            set_=update_dict,
            where=None if force_update else (TranslationChunk.status != "COMPLETED"),
        )
        session.execute(stmt)
        session.commit()
        return self.get_by_identity(session, project_id, chapter_id, chunk_index)


    def mark_conflict(self, session: Session, chunk_id: uuid.UUID) -> None:
        """Mark a chunk as CONFLICT when source_hash mismatch is detected during resume."""
        session.execute(
            update(TranslationChunk)
            .where(TranslationChunk.id == chunk_id)
            .values(status="CONFLICT", translated_text=None, updated_at=datetime.now(timezone.utc))
        )
        session.commit()
