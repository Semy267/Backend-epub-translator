import uuid
from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile, File, status
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.config import settings
from app.core.database import get_async_db
from app.repositories.project_repository import ProjectRepository
from app.repositories.chapter_repository import ChapterRepository
from app.schemas.project import ProjectCreate, ProjectUpdate, ProjectResponse
from app.schemas.chapter import ChapterResponse, ChapterPreviewResponse
from app.schemas.run import (
    RetranslateChaptersRequest,
    RetryFailedChaptersRequest,
    TranslationRunResponse,
)
from app.services.epub_service import EpubParser, validate_epub_bytes, InvalidEpubError
from app.services.pdf_to_epub import convert_pdf_to_epub, validate_pdf_bytes, InvalidPdfError
from app.services.job_service import JobService
from app.storage import get_storage_backend


router = APIRouter(prefix="/api/projects", tags=["projects"])
storage = get_storage_backend()


from app.core.security_crypto import decrypt_credential, mask_credential


def format_project_response(project) -> ProjectResponse:
    has_key = bool(project.encrypted_api_key)
    masked = mask_credential(decrypt_credential(project.encrypted_api_key)) if has_key else None
    resp = ProjectResponse.model_validate(project)
    resp.has_custom_api_key = has_key
    resp.masked_api_key = masked
    resp.has_cover = bool(getattr(project, "cover_image_path", None))
    return resp


from app.core.deps import get_current_user, get_current_user_optional
from app.models.user import User


@router.post("", response_model=ProjectResponse, status_code=status.HTTP_201_CREATED)
async def create_project(
    data: ProjectCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_async_db),
):
    from datetime import datetime, timezone, timedelta
    repo = ProjectRepository(db)
    user_id = current_user.id

    # Default to Guest mode unless explicitly authenticated as active Superadmin
    is_superadmin = bool(
        current_user
        and getattr(current_user, "role", None) == "SUPERADMIN"
        and not getattr(current_user, "is_anonymous", False)
    )
    is_guest = not is_superadmin
    expires_at = (
        datetime.now(timezone.utc) + timedelta(hours=settings.GUEST_PROJECT_EXPIRY_HOURS)
        if is_guest
        else None
    )

    project = await repo.create(data, user_id=user_id, is_guest=is_guest, expires_at=expires_at)
    await db.commit()
    await db.refresh(project)
    return format_project_response(project)


@router.get("", response_model=list[ProjectResponse])
async def list_projects(
    limit: int = Query(default=50, ge=1, le=100, description="Max items to return (1-100)"),
    offset: int = Query(default=0, ge=0, description="Offset for pagination"),
    current_user: User | None = Depends(get_current_user_optional),
    db: AsyncSession = Depends(get_async_db),
):
    if not current_user:
        return []
    repo = ProjectRepository(db)
    projects = await repo.list_all(user_id=current_user.id, limit=limit, offset=offset)
    return [format_project_response(p) for p in projects]


@router.get("/{project_id}", response_model=ProjectResponse)
async def get_project(
    project_id: uuid.UUID,
    current_user: User | None = Depends(get_current_user_optional),
    db: AsyncSession = Depends(get_async_db),
):
    if not current_user:
        raise HTTPException(status_code=404, detail="Project not found")
    repo = ProjectRepository(db)
    project = await repo.get_by_id(project_id, user_id=current_user.id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    return format_project_response(project)


@router.patch("/{project_id}", response_model=ProjectResponse)
async def update_project(
    project_id: uuid.UUID,
    data: ProjectUpdate,
    current_user: User | None = Depends(get_current_user_optional),
    db: AsyncSession = Depends(get_async_db),
):
    if not current_user:
        raise HTTPException(status_code=404, detail="Project not found")
    repo = ProjectRepository(db)
    project = await repo.get_by_id(project_id, user_id=current_user.id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    updated = await repo.update(project, data)
    await db.commit()
    await db.refresh(updated)
    return format_project_response(updated)


@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_project(
    project_id: uuid.UUID,
    current_user: User | None = Depends(get_current_user_optional),
    db: AsyncSession = Depends(get_async_db),
):
    if not current_user:
        raise HTTPException(status_code=404, detail="Project not found")
    repo = ProjectRepository(db)
    project = await repo.get_by_id(project_id, user_id=current_user.id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    if project.source_file_path:
        storage.delete(project.source_file_path)
    if project.output_file_path:
        storage.delete(project.output_file_path)
    await repo.delete(project)
    await db.commit()


@router.post("/{project_id}/upload", response_model=ProjectResponse)
async def upload_epub(
    project_id: uuid.UUID,
    file: UploadFile = File(...),
    current_user: User | None = Depends(get_current_user_optional),
    db: AsyncSession = Depends(get_async_db),
):
    if not current_user:
        raise HTTPException(status_code=404, detail="Project not found")
    repo = ProjectRepository(db)
    chapter_repo = ChapterRepository(db)
    project = await repo.get_by_id(project_id, user_id=current_user.id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    content = await file.read()
    filename_lower = (file.filename or "").lower()
    is_pdf = filename_lower.endswith(".pdf") or content.lstrip().startswith(b"%PDF-")

    try:
        if is_pdf:
            validate_pdf_bytes(content, max_size_mb=settings.MAX_FILE_SIZE_MB)
        else:
            validate_epub_bytes(content, max_size_mb=settings.MAX_FILE_SIZE_MB)
    except (InvalidEpubError, InvalidPdfError) as e:
        raise HTTPException(status_code=400, detail=str(e))

    # Strict file size validation for Guest Demo
    if project.is_guest:
        max_bytes = settings.GUEST_MAX_FILE_SIZE_MB * 1024 * 1024
        if len(content) > max_bytes:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Ukuran file ({len(content) / (1024 * 1024):.1f} MB) melebihi batas "
                    f"maksimal {settings.GUEST_MAX_FILE_SIZE_MB} MB untuk Mode Tamu (Guest Demo). "
                    "Silakan login sebagai Superadmin untuk mengunggah file novel penuh tanpa batasan."
                ),
            )

    # Save to temp location (convert PDF to EPUB if needed)
    if is_pdf:
        from pathlib import Path
        temp_path = storage.save_temp(b"", project_id)
        fallback_title = Path(file.filename or "document.pdf").stem
        try:
            convert_pdf_to_epub(content, temp_path, fallback_title=fallback_title)
        except InvalidPdfError as e:
            if temp_path.exists():
                temp_path.unlink()
            raise HTTPException(status_code=400, detail=str(e))
        stored_filename = f"{fallback_title}.epub"
    else:
        temp_path = storage.save_temp(content, project_id)
        stored_filename = file.filename or "original.epub"

    try:
        parser = EpubParser()
        epub_info = parser.parse(temp_path)
        cover_extracted = parser.extract_cover_image(temp_path)

        storage_key = storage.move_to_permanent(temp_path, project_id, stored_filename)
        cover_key = None
        if cover_extracted:
            cover_bytes, cover_ext = cover_extracted
            cover_key = storage.save_cover(project_id, cover_bytes, cover_ext)

        metadata_dict = {
            "title": epub_info.metadata.title,
            "author": epub_info.metadata.author,
            "language": epub_info.metadata.language,
        }

        await repo.update(
            project,
            {
                "name": epub_info.metadata.title if project.name == "Untitled" or not project.name else project.name,
                "source_file_path": storage_key,
                "original_filename": file.filename,
                "cover_image_path": cover_key,
                "epub_metadata": metadata_dict,
                "status": "READY",
                "cache_dir_path": storage.get_cache_dir(project_id),
            },
        )

        chapters_data = [
            {
                "project_id": project_id,
                "order": ch.order,
                "title": ch.title,
                "source_identifier": ch.path,
            }
            for ch in epub_info.chapters
        ]
        await chapter_repo.create_many(chapters_data)

        await db.commit()
        await db.refresh(project)
        return project
    except InvalidEpubError as e:
        if temp_path.exists():
            temp_path.unlink()
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        if temp_path.exists():
            temp_path.unlink()
        raise HTTPException(status_code=500, detail=f"Failed to process EPUB file: {str(e)}")


@router.get("/{project_id}/chapters", response_model=list[ChapterResponse])
async def list_chapters(
    project_id: uuid.UUID,
    current_user: User | None = Depends(get_current_user_optional),
    db: AsyncSession = Depends(get_async_db),
):
    if not current_user:
        raise HTTPException(status_code=404, detail="Project not found")
    repo = ProjectRepository(db)
    project = await repo.get_by_id(project_id, user_id=current_user.id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    chapter_repo = ChapterRepository(db)
    return await chapter_repo.list_by_project(project_id)


@router.get("/{project_id}/chapters/{chapter_id}/preview", response_model=ChapterPreviewResponse)
async def preview_chapter(
    project_id: uuid.UUID,
    chapter_id: uuid.UUID,
    current_user: User | None = Depends(get_current_user_optional),
    db: AsyncSession = Depends(get_async_db),
):
    if not current_user:
        raise HTTPException(status_code=404, detail="Project not found")
    repo = ProjectRepository(db)
    project = await repo.get_by_id(project_id, user_id=current_user.id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    chapter_repo = ChapterRepository(db)
    chapter = await chapter_repo.get_by_id(chapter_id)
    if not chapter or chapter.project_id != project_id:
        raise HTTPException(status_code=404, detail="Chapter not found")

    parser = EpubParser()
    original_html: str | None = None
    translated_html: str | None = None
    translation_available = False

    if project.source_file_path:
        source_path = storage.get_path(project.source_file_path)
        original_html = parser.extract_chapter_html(source_path, chapter.source_identifier)

    if project.output_file_path and storage.exists(project.output_file_path):
        output_path = storage.get_path(project.output_file_path)
        translated_html = parser.extract_chapter_html(output_path, chapter.source_identifier)
        if translated_html is not None:
            translation_available = True

    return ChapterPreviewResponse(
        chapter_id=chapter.id,
        title=chapter.title,
        original_html=original_html,
        translated_html=translated_html,
        translation_available=translation_available,
    )


@router.get("/{project_id}/download")
async def download_translated_epub(
    project_id: uuid.UUID,
    current_user: User | None = Depends(get_current_user_optional),
    db: AsyncSession = Depends(get_async_db),
):
    if not current_user:
        raise HTTPException(status_code=404, detail="Project not found")
    repo = ProjectRepository(db)
    project = await repo.get_by_id(project_id, user_id=current_user.id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    if not project.output_file_path or not storage.exists(project.output_file_path):
        raise HTTPException(status_code=400, detail="Translation has not been completed yet")

    output_path = storage.get_path(project.output_file_path)
    filename = f"translated_{project.original_filename or 'book.epub'}"
    return FileResponse(
        path=output_path,
        media_type="application/epub+zip",
        filename=filename,
    )


@router.post("/{project_id}/recompile", response_model=ProjectResponse)
async def recompile_project_epub(
    project_id: uuid.UUID,
    current_user: User | None = Depends(get_current_user_optional),
    db: AsyncSession = Depends(get_async_db),
):
    if not current_user:
        raise HTTPException(status_code=404, detail="Project not found")
    import asyncio
    from app.services.epub_recompiler import EpubRecompiler
    repo = ProjectRepository(db)
    project = await repo.get_by_id(project_id, user_id=current_user.id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    recompiler = EpubRecompiler(storage)
    try:
        await asyncio.to_thread(recompiler.recompile, project_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Recompilation failed: {str(e)}")

    await db.refresh(project)
    return format_project_response(project)


@router.post(
    "/{project_id}/chapters/retranslate",
    response_model=TranslationRunResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def retranslate_chapters(
    project_id: uuid.UUID,
    data: RetranslateChaptersRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_async_db),
):
    service = JobService(db)
    return await service.enqueue_retranslate(project_id, data, user_id=current_user.id)


@router.post(
    "/{project_id}/chapters/retry-failed",
    response_model=TranslationRunResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def retry_failed_chapters(
    project_id: uuid.UUID,
    data: RetryFailedChaptersRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_async_db),
):
    service = JobService(db)
    return await service.enqueue_retry_failed(project_id, data, user_id=current_user.id)


@router.post(
    "/{project_id}/resume",
    response_model=TranslationRunResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def resume_project_translation(
    project_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_async_db),
):
    service = JobService(db)
    return await service.enqueue_resume(project_id, user_id=current_user.id)


@router.get(
    "/{project_id}/runs",
    response_model=list[TranslationRunResponse],
)
async def list_project_runs(
    project_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_async_db),
):
    service = JobService(db)
    return await service.get_project_runs(project_id, user_id=current_user.id)


@router.get("/{project_id}/cover")
async def get_project_cover(
    project_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_async_db),
):
    from app.core.deps import require_project_owner

    project = await require_project_owner(project_id, current_user, db)
    if not project.cover_image_path or not storage.exists(project.cover_image_path):
        raise HTTPException(status_code=404, detail="Cover image not found")

    cover_path = storage.get_path(project.cover_image_path)
    ext = cover_path.suffix.lower()
    mime_map = {
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png": "image/png",
        ".webp": "image/webp",
        ".gif": "image/gif",
    }
    return FileResponse(
        path=cover_path,
        media_type=mime_map.get(ext, "image/jpeg"),
        headers={"Cache-Control": "private, max-age=300"},
    )


@router.post("/{project_id}/cover", response_model=ProjectResponse)
async def upload_project_cover(
    project_id: uuid.UUID,
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_async_db),
):
    from app.core.deps import require_project_owner

    project = await require_project_owner(project_id, current_user, db)
    allowed_mimes = {
        "image/jpeg": ".jpg",
        "image/jpg": ".jpg",
        "image/png": ".png",
        "image/webp": ".webp",
    }
    ctype = (file.content_type or "").lower()
    ext = allowed_mimes.get(ctype)
    if not ext:
        raise HTTPException(
            status_code=400,
            detail="Invalid image format. Only JPG, PNG, and WEBP are supported.",
        )

    content = await file.read()
    max_cover_bytes = 5 * 1024 * 1024
    if not content or len(content) > max_cover_bytes:
        raise HTTPException(
            status_code=400,
            detail="Cover image must be between 1 byte and 5 MB.",
        )

    cover_key = storage.save_cover(project_id, content, ext)
    repo = ProjectRepository(db)
    await repo.update(project, {"cover_image_path": cover_key})
    await db.commit()
    await db.refresh(project)
    return format_project_response(project)


@router.post("/{project_id}/cover/extract", response_model=ProjectResponse)
async def extract_project_cover(
    project_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_async_db),
):
    from app.core.deps import require_project_owner

    project = await require_project_owner(project_id, current_user, db)
    if not project.source_file_path or not storage.exists(project.source_file_path):
        raise HTTPException(status_code=404, detail="Source EPUB file not found")

    source_path = storage.get_path(project.source_file_path)
    extracted = EpubParser().extract_cover_image(source_path)
    if not extracted:
        raise HTTPException(status_code=404, detail="No cover image found inside this EPUB")

    cover_bytes, cover_ext = extracted
    cover_key = storage.save_cover(project_id, cover_bytes, cover_ext)
    repo = ProjectRepository(db)
    await repo.update(project, {"cover_image_path": cover_key})
    await db.commit()
    await db.refresh(project)
    return format_project_response(project)

