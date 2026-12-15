import csv
import io
import json
import uuid
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Response, status
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_async_db
from app.core.deps import get_current_user, require_project_owner
from app.models.user import User
from app.repositories.glossary_repository import GlossaryRepository
from app.schemas.glossary import GlossaryCreate, GlossaryUpdate, GlossaryResponse

router = APIRouter(tags=["glossary"])


@router.get("/api/projects/{project_id}/glossary", response_model=list[GlossaryResponse])
async def list_glossary(
    project_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_async_db),
):
    await require_project_owner(project_id, current_user, db)

    repo = GlossaryRepository(db)
    return await repo.list_by_project(project_id)


@router.post("/api/projects/{project_id}/glossary", response_model=GlossaryResponse, status_code=status.HTTP_201_CREATED)
async def add_glossary_entry(
    project_id: uuid.UUID,
    data: GlossaryCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_async_db),
):
    await require_project_owner(project_id, current_user, db)

    repo = GlossaryRepository(db)
    entry = await repo.create(project_id, data)
    await db.commit()
    await db.refresh(entry)
    return entry


@router.patch("/api/glossary/{entry_id}", response_model=GlossaryResponse)
async def update_glossary_entry(
    entry_id: uuid.UUID,
    data: GlossaryUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_async_db),
):
    repo = GlossaryRepository(db)
    entry = await repo.get_by_id(entry_id)
    if not entry:
        raise HTTPException(status_code=404, detail="Glossary entry not found")
    await require_project_owner(entry.project_id, current_user, db)

    updated = await repo.update(entry, data)
    await db.commit()
    await db.refresh(updated)
    return updated


@router.delete("/api/glossary/{entry_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_glossary_entry(
    entry_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_async_db),
):
    repo = GlossaryRepository(db)
    entry = await repo.get_by_id(entry_id)
    if not entry:
        raise HTTPException(status_code=404, detail="Glossary entry not found")
    await require_project_owner(entry.project_id, current_user, db)

    await repo.delete(entry)
    await db.commit()


@router.get("/api/projects/{project_id}/glossary/export")
async def export_glossary(
    project_id: uuid.UUID,
    format: str = "csv",
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_async_db),
):
    project = await require_project_owner(project_id, current_user, db)

    repo = GlossaryRepository(db)
    entries = await repo.list_by_project(project_id)

    if format.lower() == "tbx":
        from app.interop.tbx_handler import export_tbx
        tbx_xml = export_tbx(entries, source_lang=project.source_language, target_lang=project.target_language)
        return Response(
            content=tbx_xml,
            media_type="application/x-tbx+xml",
            headers={"Content-Disposition": f'attachment; filename="glossary_{project_id}.tbx"'},
        )
    elif format.lower() == "json":
        data = [
            {
                "source_term": e.source_term,
                "target_term": e.target_term,
                "description": e.description,
                "enabled": e.enabled,
            }
            for e in entries
        ]
        return Response(
            content=json.dumps(data, indent=2, ensure_ascii=False),
            media_type="application/json",
            headers={"Content-Disposition": f'attachment; filename="glossary_{project_id}.json"'},
        )
    else:  # csv
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(["source_term", "target_term", "description", "enabled"])
        for e in entries:
            writer.writerow([e.source_term, e.target_term, e.description or "", "true" if e.enabled else "false"])
        
        return Response(
            content=output.getvalue(),
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="glossary_{project_id}.csv"'},
        )


@router.post("/api/projects/{project_id}/glossary/import")
async def import_glossary(
    project_id: uuid.UUID,
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_async_db),
):
    await require_project_owner(project_id, current_user, db)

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

    if filename.endswith(".tbx") or filename.endswith(".xml") or "<martif" in text:
        from app.interop.tbx_handler import parse_tbx
        try:
            parsed = parse_tbx(text)
            for idx, item in enumerate(parsed, start=1):
                raw_items.append((idx, item["source_term"], item["target_term"], item.get("notes"), True))
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"Invalid TBX XML content: {str(e)}")
    elif filename.endswith(".json") or text.strip().startswith("["):
        try:
            data = json.loads(text)
            if not isinstance(data, list):
                raise ValueError("JSON root must be a list of objects")
            for idx, item in enumerate(data, start=1):
                if isinstance(item, dict):
                    raw_items.append((idx, item.get("source_term"), item.get("target_term"), item.get("description"), item.get("enabled", True)))
                else:
                    warnings.append({"row": idx, "reason": "Item is not an object — skipped"})
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"Invalid JSON content: {str(e)}")
    else:  # Assume CSV
        stream = io.StringIO(text)
        reader = csv.reader(stream)
        header = None
        for idx, row in enumerate(reader, start=1):
            if not row:
                continue
            if idx == 1 and ("source_term" in row[0] or "source" in row[0].lower()):
                header = [c.strip() for c in row]
                continue

            if len(row) >= 2:
                src = row[0].strip()
                tgt = row[1].strip()
                desc = row[2].strip() if len(row) > 2 else ""
                en_str = row[3].strip().lower() if len(row) > 3 else "true"
                enabled = en_str not in ("false", "0", "no")
                raw_items.append((idx, src, tgt, desc, enabled))
            else:
                warnings.append({"row": idx, "reason": "Row has fewer than 2 columns — skipped"})

    # Deduplicate source terms (last wins)
    seen_sources = {}
    deduped_items = []
    for idx, src, tgt, desc, enabled in raw_items:
        if not src or not tgt:
            warnings.append({"row": idx, "reason": "Empty source_term or target_term — skipped"})
            continue
        if src in seen_sources:
            warnings.append({"row": idx, "reason": f"Duplicate source_term '{src}' — last value used"})
            seen_sources[src] = (idx, src, tgt, desc, enabled)
        else:
            seen_sources[src] = (idx, src, tgt, desc, enabled)

    repo = GlossaryRepository(db)
    existing_entries = await repo.list_by_project(project_id)
    existing_map = {e.source_term: e for e in existing_entries}

    imported_count = 0
    updated_count = 0

    for idx, src, tgt, desc, enabled in seen_sources.values():
        if src in existing_map:
            entry = existing_map[src]
            data_up = GlossaryUpdate(target_term=tgt, description=desc, enabled=enabled)
            await repo.update(entry, data_up)
            updated_count += 1
        else:
            data_cr = GlossaryCreate(source_term=src, target_term=tgt, description=desc, enabled=enabled)
            await repo.create(project_id, data_cr)
            imported_count += 1

    await db.commit()

    return {
        "imported": imported_count,
        "updated": updated_count,
        "skipped": len(warnings),
        "warnings": warnings,
    }
