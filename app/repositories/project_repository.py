import uuid
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.project import Project
from app.schemas.project import ProjectCreate, ProjectUpdate


class ProjectRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def create(self, data: ProjectCreate) -> Project:
        payload = data.model_dump()
        raw_key = payload.pop("api_key", None)
        from app.core.security_crypto import encrypt_credential
        if raw_key:
            payload["encrypted_api_key"] = encrypt_credential(raw_key)

        project = Project(**payload)
        self.session.add(project)
        await self.session.flush()
        return project

    async def get_by_id(self, project_id: uuid.UUID) -> Project | None:
        result = await self.session.execute(select(Project).where(Project.id == project_id))
        return result.scalar_one_or_none()

    async def list_all(self, limit: int = 100, offset: int = 0) -> list[Project]:
        result = await self.session.execute(
            select(Project).order_by(Project.created_at.desc()).limit(limit).offset(offset)
        )
        return list(result.scalars().all())

    async def update(self, project: Project, data: ProjectUpdate | dict) -> Project:
        update_data = data if isinstance(data, dict) else data.model_dump(exclude_unset=True)
        raw_key = update_data.pop("api_key", None)
        from app.core.security_crypto import encrypt_credential
        if raw_key:
            update_data["encrypted_api_key"] = encrypt_credential(raw_key)
        elif raw_key == "":
            update_data["encrypted_api_key"] = None

        for key, value in update_data.items():
            setattr(project, key, value)
        await self.session.flush()
        return project

    async def delete(self, project: Project) -> None:
        await self.session.delete(project)
        await self.session.flush()
