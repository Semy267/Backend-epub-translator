import uuid
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.config import settings, MODEL_PRICING, estimate_cost
from app.core.database import get_async_db
from app.models.project import Project
from app.models.translation_chunk import TranslationChunk
from app.repositories.project_repository import ProjectRepository

router = APIRouter(tags=["analytics"])


@router.get("/api/projects/{project_id}/analytics")
async def get_project_analytics(project_id: uuid.UUID, db: AsyncSession = Depends(get_async_db)):
    project_repo = ProjectRepository(db)
    project = await project_repo.get_by_id(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    # Aggregate raw chunk observations
    total_chunks_res = await db.execute(
        select(func.count(TranslationChunk.id)).where(TranslationChunk.project_id == project_id)
    )
    total_chunks = total_chunks_res.scalar() or 0

    completed_chunks_res = await db.execute(
        select(func.count(TranslationChunk.id)).where(
            TranslationChunk.project_id == project_id, TranslationChunk.status == "COMPLETED"
        )
    )
    completed_chunks = completed_chunks_res.scalar() or 0

    tm_hits_res = await db.execute(
        select(func.count(TranslationChunk.id)).where(
            TranslationChunk.project_id == project_id, TranslationChunk.tm_hit == True
        )
    )
    tm_hits = tm_hits_res.scalar() or 0

    llm_calls_res = await db.execute(
        select(func.count(TranslationChunk.id)).where(
            TranslationChunk.project_id == project_id,
            TranslationChunk.tm_hit == False,
            TranslationChunk.status == "COMPLETED",
        )
    )
    llm_calls = llm_calls_res.scalar() or 0

    tokens_res = await db.execute(
        select(
            func.sum(TranslationChunk.input_tokens),
            func.sum(TranslationChunk.cached_input_tokens),
            func.sum(TranslationChunk.output_tokens),
        ).where(TranslationChunk.project_id == project_id, TranslationChunk.status == "COMPLETED")
    )
    in_tok, cache_tok, out_tok = tokens_res.first() or (0, 0, 0)
    in_tok = in_tok or 0
    cache_tok = cache_tok or 0
    out_tok = out_tok or 0

    tm_hit_rate = (tm_hits / total_chunks) if total_chunks > 0 else 0.0

    # Calculate estimated cost using configured model pricing if available
    cost = estimate_cost(
        input_tokens=in_tok,
        cached_input_tokens=cache_tok,
        output_tokens=out_tok,
        model=settings.NVIDIA_MODEL or settings.GEMINI_MODEL or "",
    )

    return {
        "project_id": str(project_id),
        "total_chunks": total_chunks,
        "completed_chunks": completed_chunks,
        "tm_hits": tm_hits,
        "llm_calls": llm_calls,
        "tm_hit_rate": round(tm_hit_rate, 4),
        "input_tokens": in_tok,
        "cached_input_tokens": cache_tok,
        "output_tokens": out_tok,
        "estimated_cost_usd": round(cost, 6) if cost is not None else None,
    }
