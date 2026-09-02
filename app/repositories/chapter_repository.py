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
