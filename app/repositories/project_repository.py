import uuid
from datetime import datetime, timezone
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.project import Project
from app.schemas.project import ProjectCreate, ProjectUpdate


class ProjectRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def create(
        self,
        data: ProjectCreate,
        user_id: uuid.UUID | None = None,
        is_guest: bool = False,
        expires_at=None,
    ) -> Project:
        payload = data.model_dump()
        raw_key = payload.pop("api_key", None)
        from app.core.security_crypto import encrypt_credential
        if raw_key:
            payload["encrypted_api_key"] = encrypt_credential(raw_key)

        if user_id:
            payload["user_id"] = user_id

        payload["is_guest"] = is_guest
        if expires_at:
            payload["expires_at"] = expires_at

        project = Project(**payload)
        self.session.add(project)
        await self.session.flush()
        return project

    async def get_by_id(self, project_id: uuid.UUID, user_id: uuid.UUID | None = None) -> Project | None:
        now = datetime.now(timezone.utc)
        stmt = select(Project).where(
            Project.id == project_id,
            or_(Project.expires_at.is_(None), Project.expires_at > now),
        )
        if user_id:
            stmt = stmt.where(Project.user_id == user_id)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_all(
        self, user_id: uuid.UUID | None = None, limit: int = 100, offset: int = 0
    ) -> list[Project]:
        if user_id is None:
            return []
        clamped_limit = min(max(1, limit), 100)
        clamped_offset = max(0, offset)
        now = datetime.now(timezone.utc)
        stmt = select(Project).where(
            Project.user_id == user_id,
            or_(Project.expires_at.is_(None), Project.expires_at > now),
        )
        stmt = stmt.order_by(Project.created_at.desc()).limit(clamped_limit).offset(clamped_offset)
        result = await self.session.execute(stmt)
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
