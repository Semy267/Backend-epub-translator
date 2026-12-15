import uuid
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_async_db
from app.core.deps import get_current_user, require_project_owner
from app.models.user import User
from app.repositories.job_repository import JobRepository
from app.schemas.job import JobResponse
from app.services.job_service import JobService

router = APIRouter(tags=["jobs"])


@router.post("/api/projects/{project_id}/translate", response_model=JobResponse, status_code=status.HTTP_202_ACCEPTED)
async def enqueue_translation(
    project_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_async_db),
):
    await require_project_owner(project_id, current_user, db)
    service = JobService(db)
    return await service.enqueue_translation(project_id, user_id=current_user.id)


@router.get("/api/projects/{project_id}/jobs", response_model=list[JobResponse])
async def list_project_jobs(
    project_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_async_db),
):
    await require_project_owner(project_id, current_user, db)
    job_repo = JobRepository(db)
    return await job_repo.list_by_project(project_id)


@router.get("/api/jobs/{job_id}", response_model=JobResponse)
async def get_job(
    job_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_async_db),
):
    job_repo = JobRepository(db)
    job = await job_repo.get_by_id(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    await require_project_owner(job.project_id, current_user, db)
    return job


@router.post("/api/jobs/{job_id}/cancel", response_model=JobResponse)
async def cancel_job(
    job_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_async_db),
):
    job_repo = JobRepository(db)
    job = await job_repo.get_by_id(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    await require_project_owner(job.project_id, current_user, db)
    service = JobService(db)
    return await service.cancel_job(job_id)


@router.post("/api/jobs/{job_id}/retry", response_model=JobResponse, status_code=status.HTTP_202_ACCEPTED)
async def retry_job(
    job_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_async_db),
):
    job_repo = JobRepository(db)
    job = await job_repo.get_by_id(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    await require_project_owner(job.project_id, current_user, db)
    service = JobService(db)
    return await service.retry_job(job_id)
