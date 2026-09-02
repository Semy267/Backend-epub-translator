import uuid
from datetime import datetime, timezone
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.translation_job import TranslationJob


class JobRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def create(self, project_id: uuid.UUID) -> TranslationJob:
        job = TranslationJob(
            project_id=project_id,
            status="QUEUED",
            progress=0.0,
            started_at=datetime.now(timezone.utc),
        )
        self.session.add(job)
        await self.session.flush()
        return job

    async def get_by_id(self, job_id: uuid.UUID) -> TranslationJob | None:
        result = await self.session.execute(select(TranslationJob).where(TranslationJob.id == job_id))
        return result.scalar_one_or_none()

    async def get_active_job(self, project_id: uuid.UUID) -> TranslationJob | None:
        result = await self.session.execute(
            select(TranslationJob)
            .where(
                TranslationJob.project_id == project_id,
                TranslationJob.status.in_(["QUEUED", "TRANSLATING", "CANCEL_REQUESTED"]),
            )
            .order_by(TranslationJob.created_at.desc())
        )
        return result.scalars().first()

    async def list_by_project(self, project_id: uuid.UUID) -> list[TranslationJob]:
        result = await self.session.execute(
            select(TranslationJob)
            .where(TranslationJob.project_id == project_id)
            .order_by(TranslationJob.created_at.desc())
        )
        return list(result.scalars().all())

    async def update_status(self, job: TranslationJob, status: str, error_message: str | None = None) -> TranslationJob:
        job.status = status
        if error_message:
            job.error_message = error_message
        if status in ["COMPLETED", "FAILED", "CANCELLED"]:
            job.completed_at = datetime.now(timezone.utc)
        await self.session.flush()
        return job
