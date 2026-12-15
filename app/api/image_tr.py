import json
import uuid
from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_async_db
from app.core.deps import get_current_user, require_project_owner
from app.models.glossary_entry import GlossaryEntry
from app.models.user import User
from app.services.image_tr_service import (
    compose_translated_image,
    detect_and_translate_image,
    get_image_tr_dir,
    image_key,
    list_chapter_images,
    list_epub_images,
    read_epub_image_bytes,
)
from app.storage import get_storage_backend

router = APIRouter(prefix="/api/projects/{project_id}/images", tags=["image-translation"])
storage = get_storage_backend()


class ImageBlockItem(BaseModel):
    src: str
    dst: str = ""
    box: list[int]
    decorative: bool = False
    color: str = "#111111"
    stroke: str | None = None
    font: str = "sans"
    bold: bool = False
    align: str = "center"


class ImageTranslateRequest(BaseModel):
    path: str


class ImageComposeRequest(BaseModel):
    path: str
    blocks: list[ImageBlockItem]


class ImageTranslateResponse(BaseModel):
    path: str
    blocks: list[ImageBlockItem]
    has_translated: bool


def _resolve_epub_path(project) -> Path:
    if not project.source_file_path:
        raise HTTPException(status_code=400, detail="Project has no uploaded EPUB/PDF yet")
    return storage.get_path(project.source_file_path)


@router.get("")
async def list_project_images(
    project_id: uuid.UUID,
    chapter_id: uuid.UUID | None = Query(None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_async_db),
):
    project = await require_project_owner(project_id, current_user, db)
    epub_path = _resolve_epub_path(project)
    if chapter_id:
        from app.models.chapter import Chapter

        chapter = await db.get(Chapter, chapter_id)
        if not chapter or chapter.project_id != project_id:
            raise HTTPException(status_code=404, detail="Chapter not found")
        return list_chapter_images(epub_path, str(project_id), chapter.source_identifier)
    return list_epub_images(epub_path, str(project_id))


@router.get("/meta")
async def get_image_translation_meta(
    project_id: uuid.UUID,
    path: str = Query(...),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_async_db),
):
    await require_project_owner(project_id, current_user, db)
    tr_dir = get_image_tr_dir(str(project_id))
    meta_file = tr_dir / f"{image_key(path)}.json"
    if not meta_file.exists():
        return {"path": path, "blocks": [], "has_translated": False}
    meta = json.loads(meta_file.read_text(encoding="utf-8"))
    out_file = tr_dir / meta.get("translated_file", "")
    return {
        "path": path,
        "blocks": meta.get("blocks", []),
        "has_translated": out_file.exists(),
    }


@router.get("/file")
async def get_project_image_file(
    project_id: uuid.UUID,
    path: str = Query(...),
    variant: str = Query(default="original", pattern="^(original|translated)$"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_async_db),
):
    project = await require_project_owner(project_id, current_user, db)
    epub_path = _resolve_epub_path(project)

    if variant == "translated":
        tr_dir = get_image_tr_dir(str(project_id))
        meta_file = tr_dir / f"{image_key(path)}.json"
        if meta_file.exists():
            meta = json.loads(meta_file.read_text(encoding="utf-8"))
            out_file = tr_dir / meta.get("translated_file", "")
            if out_file.exists():
                return Response(
                    content=out_file.read_bytes(),
                    media_type=meta.get("mime", "image/png"),
                )

    try:
        data, mime = read_epub_image_bytes(epub_path, path)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    return Response(content=data, media_type=mime)


@router.post("/translate", response_model=ImageTranslateResponse)
async def translate_project_image(
    project_id: uuid.UUID,
    payload: ImageTranslateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_async_db),
):
    project = await require_project_owner(project_id, current_user, db)
    epub_path = _resolve_epub_path(project)

    try:
        img_bytes, mime = read_epub_image_bytes(epub_path, payload.path)
    except (ValueError, FileNotFoundError) as e:
        raise HTTPException(status_code=404, detail=str(e))

    glossary_res = await db.execute(
        select(GlossaryEntry).where(
            GlossaryEntry.project_id == project_id,
            GlossaryEntry.enabled.is_(True),
        )
    )
    glossary_terms = [(g.source_term, g.target_term) for g in glossary_res.scalars().all()]

    try:
        blocks = await detect_and_translate_image(project, img_bytes, mime, glossary_terms)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Image translation failed: {exc}") from exc

    tr_dir = get_image_tr_dir(str(project_id))
    key = image_key(payload.path)
    ext = Path(payload.path).suffix.lower() or ".png"
    out_bytes, out_mime = compose_translated_image(img_bytes, blocks, ext_hint=ext)
    out_ext = ".jpg" if out_mime == "image/jpeg" else ".png"
    out_filename = f"{key}{out_ext}"
    (tr_dir / out_filename).write_bytes(out_bytes)
    (tr_dir / f"{key}.json").write_text(
        json.dumps({"path": payload.path, "blocks": blocks, "translated_file": out_filename, "mime": out_mime}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    return ImageTranslateResponse(
        path=payload.path,
        blocks=[ImageBlockItem.model_validate(b) for b in blocks],
        has_translated=True,
    )


@router.post("/compose", response_model=ImageTranslateResponse)
async def compose_project_image(
    project_id: uuid.UUID,
    payload: ImageComposeRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_async_db),
):
    project = await require_project_owner(project_id, current_user, db)
    epub_path = _resolve_epub_path(project)

    try:
        img_bytes, _ = read_epub_image_bytes(epub_path, payload.path)
    except (ValueError, FileNotFoundError) as e:
        raise HTTPException(status_code=404, detail=str(e))

    blocks_dicts = [b.model_dump() for b in payload.blocks]
    ext = Path(payload.path).suffix.lower() or ".png"
    out_bytes, out_mime = compose_translated_image(img_bytes, blocks_dicts, ext_hint=ext)

    tr_dir = get_image_tr_dir(str(project_id))
    key = image_key(payload.path)
    out_ext = ".jpg" if out_mime == "image/jpeg" else ".png"
    out_filename = f"{key}{out_ext}"
    (tr_dir / out_filename).write_bytes(out_bytes)
    (tr_dir / f"{key}.json").write_text(
        json.dumps({"path": payload.path, "blocks": blocks_dicts, "translated_file": out_filename, "mime": out_mime}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    return ImageTranslateResponse(
        path=payload.path,
        blocks=payload.blocks,
        has_translated=True,
    )
