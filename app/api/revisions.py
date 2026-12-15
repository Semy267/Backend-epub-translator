import asyncio
import uuid
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_async_db
from app.core.deps import get_current_user, require_project_owner
from app.models.glossary_entry import GlossaryEntry
from app.models.translation_chunk import TranslationChunk
from app.models.user import User
from app.providers.factory import get_provider_for_project
from app.repositories.revision_repository import RevisionRepository
from app.schemas.reader import ChunkRetranslateRequest, ChunkRetranslateResponse
from app.schemas.revision import (
    ChunkRevisionCreate,
    ChunkRevisionResponse,
    ChunkDetailResponse,
)

router = APIRouter(prefix="/api/projects/{project_id}/chapters/{chapter_id}/chunks", tags=["revisions"])


@router.get("", response_model=list[ChunkDetailResponse])
async def list_chapter_chunks_for_editing(
    project_id: uuid.UUID,
    chapter_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_async_db),
):
    await require_project_owner(project_id, current_user, db)
    repo = RevisionRepository(db)
    items = await repo.get_chapter_chunks_with_active_text(chapter_id)
    
    response = []
    for item in items:
        chk = item["chunk"]
        response.append(
            ChunkDetailResponse(
                id=chk.id,
                project_id=chk.project_id,
                chapter_id=chk.chapter_id,
                chunk_index=chk.chunk_index,
                source_text=chk.source_text,
                translated_text=chk.translated_text,
                active_text=item["active_text"],
                status=chk.status,
                quality_status=chk.quality_status,
                quality_issues=chk.quality_issues,
                has_revisions=chk.has_revisions,
                latest_revision_number=item["latest_revision_number"],
                created_at=chk.created_at,
                updated_at=chk.updated_at,
            )
        )
    return response


@router.post("/{chunk_id}/revise", response_model=ChunkRevisionResponse, status_code=status.HTTP_201_CREATED)
async def create_chunk_revision(
    project_id: uuid.UUID,
    chapter_id: uuid.UUID,
    chunk_id: uuid.UUID,
    payload: ChunkRevisionCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_async_db),
):
    await require_project_owner(project_id, current_user, db)
    repo = RevisionRepository(db)
    try:
        revision = await repo.create_revision(
            project_id=project_id,
            chapter_id=chapter_id,
            chunk_id=chunk_id,
            revised_text=payload.revised_text,
            editor_type="USER",
            comment=payload.comment,
        )
        await db.commit()
        await db.refresh(revision)
        return revision
    except ValueError as e:
        await db.rollback()
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
    except Exception as e:
        await db.rollback()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.get("/{chunk_id}/revisions", response_model=list[ChunkRevisionResponse])
async def list_chunk_revisions(
    project_id: uuid.UUID,
    chapter_id: uuid.UUID,
    chunk_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_async_db),
):
    await require_project_owner(project_id, current_user, db)
    repo = RevisionRepository(db)
    revisions = await repo.get_chunk_revisions(chunk_id)
    return revisions


@router.post("/{chunk_id}/retranslate", response_model=ChunkRetranslateResponse)
async def retranslate_single_chunk(
    project_id: uuid.UUID,
    chapter_id: uuid.UUID,
    chunk_id: uuid.UUID,
    payload: ChunkRetranslateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_async_db),
):
    project = await require_project_owner(project_id, current_user, db)
    repo = RevisionRepository(db)

    items = await repo.get_chapter_chunks_with_active_text(chapter_id)
    target_idx = next((idx for idx, item in enumerate(items) if item["chunk"].id == chunk_id), None)
    if target_idx is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Chunk not found in chapter")

    target_item = items[target_idx]
    target_chunk: TranslationChunk = target_item["chunk"]
    previous_text = target_item["active_text"]

    # Gather surrounding context
    prev_context = items[target_idx - 1]["active_text"] if target_idx > 0 else ""
    next_context = items[target_idx + 1]["active_text"] if target_idx + 1 < len(items) else ""

    # Gather relevant glossary entries
    glossary_res = await db.execute(
        select(GlossaryEntry).where(
            GlossaryEntry.project_id == project_id,
            GlossaryEntry.enabled.is_(True),
        )
    )
    glossary_entries = list(glossary_res.scalars().all())
    src_lower = target_chunk.source_text.lower()
    matched_terms = [
        f"- {g.source_term} => {g.target_term}"
        for g in glossary_entries
        if g.source_term and g.source_term.lower() in src_lower
    ]

    note_text = (payload.note or "").strip()
    prompt_parts = [
        f"You are an expert literary translator translating from {project.source_language} to {project.target_language}.",
        "Retranslate ONLY the target segment below naturally and accurately. Return ONLY the translated text without explanations, quotes, or markdown wrappers.",
    ]
    if project.custom_instructions:
        prompt_parts.append(f"Project style instructions:\n{project.custom_instructions}")
    if matched_terms:
        prompt_parts.append("Glossary terms to follow:\n" + "\n".join(matched_terms))
    if prev_context:
        prompt_parts.append(f"Previous translated segment (for context):\n{prev_context[:500]}")
    if next_context:
        prompt_parts.append(f"Next translated segment (for context):\n{next_context[:500]}")
    if previous_text:
        prompt_parts.append(f"Current translation:\n{previous_text}")
    if note_text:
        prompt_parts.append(f"User revision instruction:\n{note_text}")
    prompt_parts.append(f"Source segment to retranslate:\n{target_chunk.source_text}")

    full_prompt = "\n\n".join(prompt_parts)

    try:
        provider = get_provider_for_project(project)
        llm = provider.create_llm()
        new_translation = await asyncio.to_thread(llm.translate, full_prompt)
        new_translation = (new_translation or "").strip()
        if not new_translation:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Model returned an empty translation.",
            )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"AI retranslation failed: {exc}",
        ) from exc

    comment = f"AI Retranslate: {note_text}" if note_text else "AI Retranslate"
    revision = await repo.create_revision(
        project_id=project_id,
        chapter_id=chapter_id,
        chunk_id=chunk_id,
        revised_text=new_translation,
        editor_type="AI",
        editor_id=current_user.id,
        comment=comment,
    )
    await db.commit()

    return ChunkRetranslateResponse(
        chunk_id=chunk_id,
        previous_text=previous_text,
        revised_text=new_translation,
        revision_number=revision.revision_number,
        comment=comment,
    )
