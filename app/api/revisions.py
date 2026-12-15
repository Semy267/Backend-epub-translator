import uuid
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_async_db
from app.core.deps import get_current_user, require_project_owner
from app.models.user import User
from app.repositories.revision_repository import RevisionRepository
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
