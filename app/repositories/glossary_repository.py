import uuid
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.glossary_entry import GlossaryEntry
from app.schemas.glossary import GlossaryCreate, GlossaryUpdate


class GlossaryRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def create(self, project_id: uuid.UUID, data: GlossaryCreate) -> GlossaryEntry:
        entry = GlossaryEntry(project_id=project_id, **data.model_dump())
        self.session.add(entry)
        await self.session.flush()
        return entry

    async def get_by_id(self, entry_id: uuid.UUID) -> GlossaryEntry | None:
        result = await self.session.execute(select(GlossaryEntry).where(GlossaryEntry.id == entry_id))
        return result.scalar_one_or_none()

    async def list_by_project(self, project_id: uuid.UUID) -> list[GlossaryEntry]:
        result = await self.session.execute(
            select(GlossaryEntry)
            .where(GlossaryEntry.project_id == project_id)
            .order_by(GlossaryEntry.source_term.asc())
        )
        return list(result.scalars().all())

    async def update(self, entry: GlossaryEntry, data: GlossaryUpdate) -> GlossaryEntry:
        update_data = data.model_dump(exclude_unset=True)
        for key, value in update_data.items():
            setattr(entry, key, value)
        await self.session.flush()
        return entry

    async def delete(self, entry: GlossaryEntry) -> None:
        await self.session.delete(entry)
        await self.session.flush()
