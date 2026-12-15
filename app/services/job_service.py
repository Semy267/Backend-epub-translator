import uuid
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from app.repositories.project_repository import ProjectRepository
from app.repositories.job_repository import JobRepository
from app.repositories.run_repository import RunRepository
from app.repositories.chapter_repository import ChapterRepository
from app.schemas.job import JobResponse
from app.schemas.run import (
    RetranslateChaptersRequest,
    RetryFailedChaptersRequest,
    TranslationRunResponse,
)
from app.workers.translation_task import translate_book_task
from app.core.celery_app import celery_app



class JobService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.project_repo = ProjectRepository(db)
        self.job_repo = JobRepository(db)
        self.run_repo = RunRepository(db)
        self.chapter_repo = ChapterRepository(db)

    async def enqueue_translation(self, project_id: uuid.UUID, force: bool = False, user_id: uuid.UUID | None = None) -> JobResponse:
        project = await self.project_repo.get_by_id(project_id, user_id=user_id)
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

        # Create TranslationRun
        run = await self.run_repo.create(
            project_id=project_id,
            type="INITIAL",
            model=project.llm_model,
            provider=project.llm_provider,
            ignore_tm=False,
            use_glossary=True,
        )

        job = await self.job_repo.create(project_id)
        job.run_id = run.id
        run.job_id = job.id
        await self.project_repo.update(project, {"status": "QUEUED"})
        await self.db.commit()
        await self.db.refresh(job)

        # Trigger Celery async task
        try:
            task = translate_book_task.delay(str(job.id), str(run.id))
            job.celery_task_id = task.id
            await self.db.commit()
            await self.db.refresh(job)
        except Exception as e:
            # If celery dispatch fails, mark job and run as FAILED
            await self.job_repo.update_status(job, "FAILED", error_message=f"Task dispatch failed: {str(e)}")
            await self.run_repo.update_status(run, "FAILED")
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
        from datetime import datetime, timezone
        from sqlalchemy import update
        from app.models.project import Project
        from app.models.translation_run import TranslationRun

        job = await self.job_repo.get_by_id(job_id)
        if not job:
            raise HTTPException(status_code=404, detail="Job not found")

        if job.status not in ["QUEUED", "TRANSLATING", "CANCEL_REQUESTED"]:
            raise HTTPException(status_code=400, detail=f"Job cannot be cancelled in state '{job.status}'")

        # Revoke the Celery task; update DB immediately to CANCELLED so UI doesn't hang forever
        # if the task was still QUEUED or killed via SIGKILL before reaching CancellationRequestedError.
        if job.celery_task_id:
            try:
                celery_app.control.revoke(str(job.celery_task_id), terminate=True, signal="SIGKILL")
            except Exception:
                pass

        now_cancel = datetime.now(timezone.utc)
        job.status = "CANCELLED"
        job.completed_at = now_cancel
        job.updated_at = now_cancel

        await self.db.execute(
            update(Project)
            .where(Project.id == job.project_id)
            .values(status="READY", updated_at=now_cancel)
        )
        if job.run_id:
            await self.db.execute(
                update(TranslationRun)
                .where(TranslationRun.id == job.run_id)
                .values(status="CANCELLED", completed_at=now_cancel)
            )

        await self.db.commit()
        await self.db.refresh(job)
        return JobResponse.model_validate(job)

    async def enqueue_retranslate(
        self,
        project_id: uuid.UUID,
        request: RetranslateChaptersRequest,
        user_id: uuid.UUID | None = None,
    ) -> TranslationRunResponse:
        project = await self.project_repo.get_by_id(project_id, user_id=user_id)
        if not project:
            raise HTTPException(status_code=404, detail="Project not found")

        if not project.source_file_path:
            raise HTTPException(status_code=400, detail="No EPUB file has been uploaded for this project")

        # Validate chapters belong to this project
        chapters = await self.chapter_repo.get_by_ids(project_id, request.chapter_ids)
        if len(chapters) != len(request.chapter_ids):
            raise HTTPException(status_code=400, detail="One or more specified chapters do not exist in this project")

        # Check for active job lock
        active_job = await self.job_repo.get_active_job(project_id)
        if active_job:
            raise HTTPException(
                status_code=409,
                detail={
                    "error": "PROJECT_ALREADY_TRANSLATING",
                    "message": "Project already has an active translation job in progress",
                    "existing_job_id": str(active_job.id),
                },
            )

        # Create TranslationRun for RETRANSLATE
        run = await self.run_repo.create(
            project_id=project_id,
            type="RETRANSLATE",
            model=project.llm_model,
            provider=project.llm_provider,
            ignore_tm=request.ignore_tm,
            use_glossary=request.use_glossary,
            use_previous_as_input=request.use_previous_as_input,
            custom_instructions=request.custom_instructions,
            selected_chapter_ids=[str(cid) for cid in request.chapter_ids],
        )

        job = await self.job_repo.create(project_id)
        job.run_id = run.id
        run.job_id = job.id

        # Update selected chapters status to PENDING for the run
        await self.chapter_repo.update_status_bulk(request.chapter_ids, "PENDING")
        await self.project_repo.update(project, {"status": "QUEUED"})
        await self.db.commit()
        await self.db.refresh(run)
        await self.db.refresh(job)

        try:
            task = translate_book_task.delay(str(job.id), str(run.id))
            job.celery_task_id = task.id
            await self.db.commit()
            await self.db.refresh(run)
        except Exception as e:
            await self.job_repo.update_status(job, "FAILED", error_message=f"Task dispatch failed: {str(e)}")
            await self.run_repo.update_status(run, "FAILED")
            await self.project_repo.update(project, {"status": "FAILED"})
            await self.db.commit()

        return TranslationRunResponse.model_validate(run)

    async def enqueue_retry_failed(
        self,
        project_id: uuid.UUID,
        request: RetryFailedChaptersRequest,
        user_id: uuid.UUID | None = None,
    ) -> TranslationRunResponse:
        project = await self.project_repo.get_by_id(project_id, user_id=user_id)
        if not project:
            raise HTTPException(status_code=404, detail="Project not found")

        if not project.source_file_path:
            raise HTTPException(status_code=400, detail="No EPUB file has been uploaded for this project")

        if request.chapter_ids:
            target_chapters = await self.chapter_repo.get_by_ids(project_id, request.chapter_ids)
        else:
            target_chapters = await self.chapter_repo.get_failed_chapters(project_id)

        if not target_chapters:
            raise HTTPException(status_code=400, detail="No failed or refused chapters found to retry")

        active_job = await self.job_repo.get_active_job(project_id)
        if active_job:
            raise HTTPException(
                status_code=409,
                detail={
                    "error": "PROJECT_ALREADY_TRANSLATING",
                    "message": "Project already has an active translation job in progress",
                    "existing_job_id": str(active_job.id),
                },
            )

        target_ids = [ch.id for ch in target_chapters]
        run = await self.run_repo.create(
            project_id=project_id,
            type="RETRY",
            model=project.llm_model,
            provider=project.llm_provider,
            ignore_tm=request.ignore_tm,
            use_glossary=request.use_glossary,
            selected_chapter_ids=[str(cid) for cid in target_ids],
        )

        job = await self.job_repo.create(project_id)
        job.run_id = run.id
        run.job_id = job.id

        await self.chapter_repo.update_status_bulk(target_ids, "PENDING")
        await self.project_repo.update(project, {"status": "QUEUED"})
        await self.db.commit()
        await self.db.refresh(run)
        await self.db.refresh(job)

        try:
            task = translate_book_task.delay(str(job.id), str(run.id))
            job.celery_task_id = task.id
            await self.db.commit()
            await self.db.refresh(run)
        except Exception as e:
            await self.job_repo.update_status(job, "FAILED", error_message=f"Task dispatch failed: {str(e)}")
            await self.run_repo.update_status(run, "FAILED")
            await self.project_repo.update(project, {"status": "FAILED"})
            await self.db.commit()

        return TranslationRunResponse.model_validate(run)

    async def enqueue_resume(
        self,
        project_id: uuid.UUID,
        user_id: uuid.UUID | None = None,
    ) -> TranslationRunResponse:
        project = await self.project_repo.get_by_id(project_id, user_id=user_id)
        if not project:
            raise HTTPException(status_code=404, detail="Project not found")

        if not project.source_file_path:
            raise HTTPException(status_code=400, detail="No EPUB file has been uploaded for this project")

        active_job = await self.job_repo.get_active_job(project_id)
        if active_job:
            raise HTTPException(
                status_code=409,
                detail={
                    "error": "PROJECT_ALREADY_TRANSLATING",
                    "message": "Project already has an active translation job in progress",
                    "existing_job_id": str(active_job.id),
                },
            )

        run = await self.run_repo.create(
            project_id=project_id,
            type="RESUME",
            model=project.llm_model,
            provider=project.llm_provider,
            ignore_tm=False,
            use_glossary=True,
        )

        job = await self.job_repo.create(project_id)
        job.run_id = run.id
        run.job_id = job.id

        await self.project_repo.update(project, {"status": "QUEUED"})
        await self.db.commit()
        await self.db.refresh(run)
        await self.db.refresh(job)

        try:
            task = translate_book_task.delay(str(job.id), str(run.id))
            job.celery_task_id = task.id
            await self.db.commit()
            await self.db.refresh(run)
        except Exception as e:
            await self.job_repo.update_status(job, "FAILED", error_message=f"Task dispatch failed: {str(e)}")
            await self.run_repo.update_status(run, "FAILED")
            await self.project_repo.update(project, {"status": "FAILED"})
            await self.db.commit()

        return TranslationRunResponse.model_validate(run)

    async def get_project_runs(
        self, project_id: uuid.UUID, user_id: uuid.UUID | None = None
    ) -> list[TranslationRunResponse]:
        project = await self.project_repo.get_by_id(project_id, user_id=user_id)
        if not project:
            raise HTTPException(status_code=404, detail="Project not found")

        runs = await self.run_repo.list_by_project(project_id)
        return [TranslationRunResponse.model_validate(r) for r in runs]

