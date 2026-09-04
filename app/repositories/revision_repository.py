import uuid
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.chunk_revision import ChunkRevision
from app.models.translation_chunk import TranslationChunk


class RevisionRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def create_revision(
        self,
        project_id: uuid.UUID,
        chapter_id: uuid.UUID,
        chunk_id: uuid.UUID,
        revised_text: str,
        editor_type: str = "USER",
        editor_id: uuid.UUID | None = None,
        comment: str | None = None,
    ) -> ChunkRevision:
        # Fetch target chunk
        res = await self.session.execute(
            select(TranslationChunk).where(TranslationChunk.id == chunk_id)
        )
        chunk = res.scalar_one_or_none()
        if not chunk:
            raise ValueError(f"Translation chunk {chunk_id} not found")

        # Determine next revision number
        count_res = await self.session.execute(
            select(func.count(ChunkRevision.id)).where(ChunkRevision.chunk_id == chunk_id)
        )
        current_count = count_res.scalar() or 0
        revision_number = current_count + 1

        # Determine previous text
        if current_count > 0:
            latest_res = await self.session.execute(
                select(ChunkRevision)
                .where(ChunkRevision.chunk_id == chunk_id)
                .order_by(ChunkRevision.revision_number.desc())
                .limit(1)
            )
            latest_rev = latest_res.scalar_one_or_none()
            previous_text = latest_rev.revised_text if latest_rev else chunk.translated_text
        else:
            previous_text = chunk.translated_text or chunk.source_text

        revision = ChunkRevision(
            id=uuid.uuid4(),
            project_id=project_id,
            chapter_id=chapter_id,
            chunk_id=chunk_id,
            revision_number=revision_number,
            previous_text=previous_text,
            revised_text=revised_text,
            editor_type=editor_type,
            editor_id=editor_id,
            comment=comment,
        )
        self.session.add(revision)

        # Mark chunk as having manual revisions
        chunk.has_revisions = True
        await self.session.flush()
        return revision

    async def get_chunk_revisions(self, chunk_id: uuid.UUID) -> list[ChunkRevision]:
        res = await self.session.execute(
            select(ChunkRevision)
            .where(ChunkRevision.chunk_id == chunk_id)
            .order_by(ChunkRevision.revision_number.asc())
        )
        return list(res.scalars().all())

    async def get_latest_revision(self, chunk_id: uuid.UUID) -> ChunkRevision | None:
        res = await self.session.execute(
            select(ChunkRevision)
            .where(ChunkRevision.chunk_id == chunk_id)
            .order_by(ChunkRevision.revision_number.desc())
            .limit(1)
        )
        return res.scalar_one_or_none()

    async def get_chapter_chunks_with_active_text(
        self, chapter_id: uuid.UUID
    ) -> list[dict]:
        """
        Retrieves all chunks for a chapter ordered by chunk_index,
        resolving active_text from the latest revision if present.
        """
        chunk_res = await self.session.execute(
            select(TranslationChunk)
            .where(TranslationChunk.chapter_id == chapter_id)
            .order_by(TranslationChunk.chunk_index.asc())
        )
        chunks = chunk_res.scalars().all()

        results = []
        for chk in chunks:
            latest_rev = None
            if chk.has_revisions:
                latest_rev = await self.get_latest_revision(chk.id)

            if latest_rev:
                active_text = latest_rev.revised_text
                latest_rev_num = latest_rev.revision_number
            elif chk.status == "REFUSED" or not chk.translated_text:
                active_text = chk.source_text
                latest_rev_num = 0
            else:
                active_text = chk.translated_text
                latest_rev_num = 0

            results.append({
                "chunk": chk,
                "active_text": active_text,
                "latest_revision_number": latest_rev_num,
            })
        return results
