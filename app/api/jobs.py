import uuid
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_async_db
from app.repositories.project_repository import ProjectRepository
from app.repositories.job_repository import JobRepository
from app.schemas.job import JobResponse
from app.services.job_service import JobService

router = APIRouter(tags=["jobs"])


@router.post("/api/projects/{project_id}/translate", response_model=JobResponse, status_code=status.HTTP_202_ACCEPTED)
async def enqueue_translation(project_id: uuid.UUID, db: AsyncSession = Depends(get_async_db)):
    service = JobService(db)
    return await service.enqueue_translation(project_id)


@router.get("/api/projects/{project_id}/jobs", response_model=list[JobResponse])
async def list_project_jobs(project_id: uuid.UUID, db: AsyncSession = Depends(get_async_db)):
    project_repo = ProjectRepository(db)
    project = await project_repo.get_by_id(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    job_repo = JobRepository(db)
    return await job_repo.list_by_project(project_id)


@router.get("/api/jobs/{job_id}", response_model=JobResponse)
async def get_job(job_id: uuid.UUID, db: AsyncSession = Depends(get_async_db)):
    job_repo = JobRepository(db)
    job = await job_repo.get_by_id(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return job


@router.post("/api/jobs/{job_id}/cancel", response_model=JobResponse)
async def cancel_job(job_id: uuid.UUID, db: AsyncSession = Depends(get_async_db)):
    service = JobService(db)
    return await service.cancel_job(job_id)


@router.post("/api/jobs/{job_id}/retry", response_model=JobResponse, status_code=status.HTTP_202_ACCEPTED)
async def retry_job(job_id: uuid.UUID, db: AsyncSession = Depends(get_async_db)):
    service = JobService(db)
    return await service.retry_job(job_id)
