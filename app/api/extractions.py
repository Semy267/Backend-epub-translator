import uuid
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_async_db
from app.core.deps import get_current_user, require_project_owner
from app.models.project import Project
from app.models.user import User
from app.models.extraction_run import ExtractionRun
from app.models.extracted_candidate_term import ExtractedCandidateTerm
from app.schemas.extraction import (
    ExtractionCreateRequest,
    ExtractionRunResponse,
    CandidateTermResponse,
    CandidateReviewRequest,
)
from app.extraction.extraction_service import ExtractionService
from app.workers.extraction_task import extract_entities_task

router = APIRouter(prefix="/api/v1/projects/{project_id}/extractions", tags=["extractions"])


@router.post("", response_model=ExtractionRunResponse, status_code=status.HTTP_202_ACCEPTED)
async def create_extraction_run(
    project_id: uuid.UUID,
    payload: ExtractionCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_async_db),
):
    await require_project_owner(project_id, current_user, db)

    model_name = settings.NVIDIA_MODEL if settings.LLM_PROVIDER == "qwen_nvidia" else settings.GEMINI_MODEL
    run = ExtractionRun(
        project_id=project_id,
        status="PENDING",
        model=model_name,
        sample_budget_tokens=payload.sample_budget_tokens,
    )
    db.add(run)
    await db.commit()
    await db.refresh(run)

    # Dispatch Celery worker asynchronously
    try:
        extract_entities_task.delay(str(run.id))
    except Exception as exc:
        run.status = "FAILED"
        run.error_message = f"Failed to enqueue task: {exc}"
        await db.commit()
        await db.refresh(run)

    return run


@router.get("/runs", response_model=list[ExtractionRunResponse])
async def list_extraction_runs(
    project_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_async_db),
):
    await require_project_owner(project_id, current_user, db)
    result = await db.execute(
        select(ExtractionRun)
        .where(ExtractionRun.project_id == project_id)
        .order_by(ExtractionRun.created_at.desc())
    )
    return list(result.scalars().all())


@router.get("/candidates", response_model=list[CandidateTermResponse])
async def list_candidates(
    project_id: uuid.UUID,
    run_id: Optional[uuid.UUID] = Query(None),
    status_filter: Optional[str] = Query(None, alias="status"),
    term_type: Optional[str] = Query(None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_async_db),
):
    await require_project_owner(project_id, current_user, db)
    stmt = select(ExtractedCandidateTerm).where(ExtractedCandidateTerm.project_id == project_id)
    if run_id:
        stmt = stmt.where(ExtractedCandidateTerm.extraction_run_id == run_id)
    if status_filter:
        stmt = stmt.where(ExtractedCandidateTerm.status == status_filter)
    if term_type:
        stmt = stmt.where(ExtractedCandidateTerm.term_type == term_type)

    stmt = stmt.order_by(ExtractedCandidateTerm.confidence.desc(), ExtractedCandidateTerm.created_at.desc())
    result = await db.execute(stmt)
    return list(result.scalars().all())


@router.post("/candidates/{candidate_id}/review", response_model=CandidateTermResponse)
async def review_candidate_term(
    project_id: uuid.UUID,
    candidate_id: uuid.UUID,
    payload: CandidateReviewRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_async_db),
):
    await require_project_owner(project_id, current_user, db)
    # Retrieve sync session via run_sync to use the unified review_candidate boundary
    candidate = await db.get(ExtractedCandidateTerm, candidate_id)
    if not candidate or candidate.project_id != project_id:
        raise HTTPException(status_code=404, detail="Candidate term not found")

    action = payload.action.upper().strip()
    if action not in ("ACCEPT", "REJECT", "EDIT"):
        raise HTTPException(status_code=400, detail="Action must be ACCEPT, REJECT, or EDIT")

    edited_data = None
    if action == "EDIT":
        edited_data = {
            "source_term": payload.edited_source_term or candidate.source_term,
            "suggested_translation": payload.edited_suggested_translation or candidate.suggested_translation,
            "notes": payload.edited_notes or candidate.notes,
            "accept_after_edit": payload.accept_after_edit,
        }

    # Execute review logic inside the session
    from app.core.database_sync import SyncSessionLocal
    with SyncSessionLocal() as sync_db:
        service = ExtractionService()
        updated_candidate = service.review_candidate(
            db=sync_db,
            candidate_id=candidate_id,
            action=action,
            edited_data=edited_data,
        )

    if not updated_candidate:
        raise HTTPException(status_code=404, detail="Candidate not found during review execution")

    # Refresh in async session
    await db.refresh(candidate)
    return candidate
