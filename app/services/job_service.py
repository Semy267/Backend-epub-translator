import uuid
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from app.repositories.project_repository import ProjectRepository
from app.repositories.job_repository import JobRepository
from app.schemas.job import JobResponse
from app.workers.translation_task import translate_book_task
from app.core.celery_app import celery_app


class JobService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.project_repo = ProjectRepository(db)
        self.job_repo = JobRepository(db)

    async def enqueue_translation(self, project_id: uuid.UUID, force: bool = False) -> JobResponse:
        project = await self.project_repo.get_by_id(project_id)
        if not project:
            raise HTTPException(status_code=404, detail="Project not found")

        if not project.source_file_path:
            raise HTTPException(status_code=400, detail="No EPUB file has been uploaded for this project")

        # Check project lock: only one active job per project
        active_job = await self.job_repo.get_active_job(project_id)
        if active_job:
            if force:
                await self.job_repo.update_status(active_job, "FAILED", error_message="Replaced by new translation request")
                await self.db.commit()
            else:
                raise HTTPException(
                    status_code=409,
                    detail={
                        "error": "PROJECT_ALREADY_TRANSLATING",
                        "message": "Project already has an active translation job in progress",
                        "existing_job_id": str(active_job.id),
                    },
                )

        job = await self.job_repo.create(project_id)
        await self.project_repo.update(project, {"status": "QUEUED"})
        await self.db.commit()
        await self.db.refresh(job)

        # Trigger Celery async task
        try:
            task = translate_book_task.delay(str(job.id))
            job.celery_task_id = task.id
            await self.db.commit()
            await self.db.refresh(job)
        except Exception as e:
            # If celery dispatch fails, mark job as FAILED
            await self.job_repo.update_status(job, "FAILED", error_message=f"Task dispatch failed: {str(e)}")
            await self.project_repo.update(project, {"status": "FAILED"})
            await self.db.commit()

        return JobResponse.model_validate(job)

    async def retry_job(self, job_id: uuid.UUID) -> JobResponse:
        job = await self.job_repo.get_by_id(job_id)
        if not job:
            raise HTTPException(status_code=404, detail="Job not found")

        if job.status in ["QUEUED", "TRANSLATING", "CANCEL_REQUESTED"]:
            # Revoke the Celery task so it stops writing progress back to DB
            if job.celery_task_id:
                celery_app.control.revoke(str(job.celery_task_id), terminate=True, signal="SIGKILL")
            await self.job_repo.update_status(job, "FAILED", error_message="Retried by user")
            await self.db.commit()

        return await self.enqueue_translation(job.project_id, force=True)

    async def cancel_job(self, job_id: uuid.UUID) -> JobResponse:
        job = await self.job_repo.get_by_id(job_id)
        if not job:
            raise HTTPException(status_code=404, detail="Job not found")

        if job.status not in ["QUEUED", "TRANSLATING"]:
            raise HTTPException(status_code=400, detail=f"Job cannot be cancelled in state '{job.status}'")

        # Revoke the Celery task first, then mark as CANCEL_REQUESTED
        if job.celery_task_id:
            celery_app.control.revoke(str(job.celery_task_id), terminate=True, signal="SIGKILL")

        await self.job_repo.update_status(job, "CANCEL_REQUESTED")
        await self.db.commit()
        await self.db.refresh(job)
        return JobResponse.model_validate(job)
