import uuid
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.chapter import Chapter


class ChapterRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def create_many(self, chapters_data: list[dict]) -> list[Chapter]:
        chapters = [Chapter(**data) for data in chapters_data]
        self.session.add_all(chapters)
        await self.session.flush()
        return chapters

    async def get_by_id(self, chapter_id: uuid.UUID) -> Chapter | None:
        result = await self.session.execute(select(Chapter).where(Chapter.id == chapter_id))
        return result.scalar_one_or_none()

    async def list_by_project(self, project_id: uuid.UUID) -> list[Chapter]:
        result = await self.session.execute(
            select(Chapter).where(Chapter.project_id == project_id).order_by(Chapter.order.asc())
        )
        return list(result.scalars().all())

    async def get_by_ids(self, project_id: uuid.UUID, chapter_ids: list[uuid.UUID]) -> list[Chapter]:
        result = await self.session.execute(
            select(Chapter)
            .where(Chapter.project_id == project_id, Chapter.id.in_(chapter_ids))
            .order_by(Chapter.order.asc())
        )
        return list(result.scalars().all())

    async def get_failed_chapters(self, project_id: uuid.UUID) -> list[Chapter]:
        result = await self.session.execute(
            select(Chapter)
            .where(Chapter.project_id == project_id, Chapter.status.in_(["FAILED", "REFUSED"]))
            .order_by(Chapter.order.asc())
        )
        return list(result.scalars().all())

    async def update_status_bulk(self, chapter_ids: list[uuid.UUID], status: str) -> None:
        from sqlalchemy import update
        await self.session.execute(
            update(Chapter).where(Chapter.id.in_(chapter_ids)).values(status=status)
        )
        await self.session.flush()

