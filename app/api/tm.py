import csv
import io
import json
import uuid
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_async_db
from app.models.project import Project
from app.models.translation_memory import TranslationMemory
from app.interop.tmx_handler import export_tmx, parse_tmx
from app.services.tm_service import TMService, compute_source_hash

router = APIRouter(tags=["translation_memory"])


@router.get("/api/projects/{project_id}/tm/export")
async def export_project_tm(
    project_id: uuid.UUID, format: str = "tmx", db: AsyncSession = Depends(get_async_db)
):
    proj_res = await db.execute(select(Project).where(Project.id == project_id))
    project = proj_res.scalar_one_or_none()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    tm_res = await db.execute(
        select(TranslationMemory).where(TranslationMemory.project_id == project_id)
    )
    entries = tm_res.scalars().all()

    fmt = format.lower()
    if fmt == "tmx":
        xml_content = export_tmx(
            entries,
            source_lang=project.source_language,
            target_lang=project.target_language,
        )
        return Response(
            content=xml_content,
            media_type="application/x-tmx+xml",
            headers={"Content-Disposition": f'attachment; filename="tm_{project_id}.tmx"'},
        )
    elif fmt == "json":
        data = [
            {
                "source_text": e.source_text,
                "translated_text": e.translated_text,
                "source_language": e.source_language,
                "target_language": e.target_language,
                "use_count": e.use_count,
            }
            for e in entries
        ]
        return Response(
            content=json.dumps(data, indent=2, ensure_ascii=False),
            media_type="application/json",
            headers={"Content-Disposition": f'attachment; filename="tm_{project_id}.json"'},
        )
    else:  # csv
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(["source_text", "translated_text", "source_language", "target_language"])
        for e in entries:
            writer.writerow([e.source_text, e.translated_text, e.source_language, e.target_language])

        return Response(
            content=output.getvalue(),
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="tm_{project_id}.csv"'},
        )


@router.post("/api/projects/{project_id}/tm/import")
async def import_project_tm(
    project_id: uuid.UUID, file: UploadFile = File(...), db: AsyncSession = Depends(get_async_db)
):
    proj_res = await db.execute(select(Project).where(Project.id == project_id))
    project = proj_res.scalar_one_or_none()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    content_bytes = await file.read()
    MAX_IMPORT_BYTES = 25 * 1024 * 1024  # 25 MB limit
    if len(content_bytes) > MAX_IMPORT_BYTES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Ukuran file import ({len(content_bytes) / (1024*1024):.1f} MB) melebihi batas maksimal 25 MB",
        )

    # XML Entity Expansion defense
    if b"<!ENTITY" in content_bytes.upper():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Security error: Prohibited XML <!ENTITY declaration detected",
        )

    filename = file.filename or ""
    text = content_bytes.decode("utf-8-sig", errors="replace")

    raw_items = []
    warnings = []

    if filename.endswith(".tmx") or filename.endswith(".xml") or "<tmx" in text:
        try:
            parsed = parse_tmx(text)
            for item in parsed:
                raw_items.append(item)
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"Invalid TMX XML: {str(e)}")
    elif filename.endswith(".json") or text.strip().startswith("["):
        try:
            data = json.loads(text)
            if not isinstance(data, list):
                raise ValueError("JSON root must be a list of objects")
            for item in data:
                if isinstance(item, dict) and "source_text" in item and "translated_text" in item:
                    raw_items.append(item)
                else:
                    warnings.append("Skipped item lacking source_text or translated_text")
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"Invalid JSON: {str(e)}")
    else:  # Assume CSV
        stream = io.StringIO(text)
        reader = csv.reader(stream)
        for idx, row in enumerate(reader, start=1):
            if not row:
                continue
            if idx == 1 and ("source_text" in row[0] or "source" in row[0].lower()):
                continue
            if len(row) >= 2:
                raw_items.append({
                    "source_text": row[0].strip(),
                    "translated_text": row[1].strip(),
                    "source_language": row[2].strip() if len(row) > 2 else project.source_language,
                    "target_language": row[3].strip() if len(row) > 3 else project.target_language,
                })

    imported_count = 0
    updated_count = 0

    for item in raw_items:
        src = item.get("source_text", "").strip()
        tgt = item.get("translated_text", "").strip()
        src_lang = item.get("source_language", project.source_language)
        tgt_lang = item.get("target_language", project.target_language)

        if not src or not tgt:
            continue

        s_hash = compute_source_hash(src)

        existing_res = await db.execute(
            select(TranslationMemory).where(
                TranslationMemory.project_id == project_id,
                TranslationMemory.source_hash == s_hash,
                TranslationMemory.source_language == src_lang,
                TranslationMemory.target_language == tgt_lang,
            )
        )
        existing = existing_res.scalar_one_or_none()

        if existing:
            existing.translated_text = tgt
            existing.use_count += 1
            updated_count += 1
        else:
            new_tm = TranslationMemory(
                id=uuid.uuid4(),
                project_id=project_id,
                source_language=src_lang,
                target_language=tgt_lang,
                source_text=src,
                translated_text=tgt,
                source_hash=s_hash,
                use_count=1,
            )
            db.add(new_tm)
            imported_count += 1

    await db.commit()

    return {
        "imported": imported_count,
        "updated": updated_count,
        "warnings": warnings,
    }


@router.get("/api/projects/{project_id}/tm/semantic-search")
async def semantic_search_tm(
    project_id: uuid.UUID,
    query: str,
    limit: int = 3,
    min_similarity: float = 0.70,
    db: AsyncSession = Depends(get_async_db),
):
    proj_res = await db.execute(select(Project).where(Project.id == project_id))
    project = proj_res.scalar_one_or_none()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    from app.core.database_sync import SyncSessionLocal
    from app.services.semantic_tm_service import SemanticTMService
    service = SemanticTMService()

    with SyncSessionLocal() as session:
        results = service.find_similar(
            session=session,
            project_id=project_id,
            source_language=project.source_language,
            target_language=project.target_language,
            query_text=query,
            limit=limit,
            min_similarity=min_similarity,
            global_tm_enabled=project.global_tm_enabled,
        )

    return results
