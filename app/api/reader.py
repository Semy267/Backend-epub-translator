import html
import re
import uuid
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import flag_modified

from app.core.database import get_async_db
from app.core.deps import get_current_user, require_project_owner
from app.models.chapter import Chapter
from app.models.translation_chunk import TranslationChunk
from app.models.user import User
from app.repositories.revision_repository import RevisionRepository
from app.schemas.reader import (
    ReaderStatePayload,
    SearchHit,
    SearchResponse,
    TermReplaceRequest,
    TermReplaceResponse,
)

router = APIRouter(prefix="/api/projects/{project_id}", tags=["reader"])


MIN_QUERY = 2
DEFAULT_SEARCH_LIMIT = 50
MAX_SEARCH_LIMIT = 100
BEFORE_MAX = 60
AFTER_MAX = 80
ELLIPSIS = "…"


def _build_snippet(text: str | None, query: str) -> str:
    if not text:
        return ""
    clean = " ".join(text.split())
    parts = [re.escape(p) for p in query.strip().split() if p]
    if not parts:
        return clean[: BEFORE_MAX + AFTER_MAX]
    match = re.search(r"\s+".join(parts), clean, re.IGNORECASE)
    if not match:
        return clean[: BEFORE_MAX + AFTER_MAX] + (ELLIPSIS if len(clean) > BEFORE_MAX + AFTER_MAX else "")

    at = match.start()
    end = match.end()
    before = clean[:at]
    if len(before) > BEFORE_MAX:
        cut = before[-BEFORE_MAX:]
        if not before[len(before) - BEFORE_MAX - 1].isspace() and not cut[0].isspace():
            ws = cut.find(" ")
            if ws != -1:
                cut = cut[ws:].lstrip()
        before = ELLIPSIS + cut.lstrip()

    after = clean[end:]
    if len(after) > AFTER_MAX:
        cut = after[:AFTER_MAX]
        if not after[AFTER_MAX].isspace() and not cut[-1].isspace():
            ws = cut.rfind(" ")
            if ws > 0:
                cut = cut[:ws].rstrip()
        after = cut.rstrip() + ELLIPSIS

    return f"{before}{clean[at:end]}{after}"


async def _resolve_active_texts(
    db: AsyncSession, chunks: list[TranslationChunk]
) -> dict[uuid.UUID, str]:
    rev_repo = RevisionRepository(db)
    active_map: dict[uuid.UUID, str] = {}
    for chk in chunks:
        if chk.has_revisions:
            latest = await rev_repo.get_latest_revision(chk.id)
            if latest:
                active_map[chk.id] = latest.revised_text
                continue
        active_map[chk.id] = chk.translated_text or ""
    return active_map


@router.get("/search", response_model=SearchResponse)
async def search_project_text(
    project_id: uuid.UUID,
    q: str = Query(..., min_length=MIN_QUERY, max_length=200),
    scope: str = Query(default="all", pattern="^(all|source|translated)$"),
    limit: int = Query(default=DEFAULT_SEARCH_LIMIT, ge=1, le=MAX_SEARCH_LIMIT),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_async_db),
):
    await require_project_owner(project_id, current_user, db)
    trimmed = q.strip()
    if len(trimmed) < MIN_QUERY:
        return SearchResponse(query=q, total=0, hits=[])
    parts = [re.escape(p) for p in trimmed.split() if p]
    matcher = re.compile(r"\s+".join(parts), re.IGNORECASE)

    stmt = (
        select(TranslationChunk, Chapter)
        .join(Chapter, TranslationChunk.chapter_id == Chapter.id)
        .where(TranslationChunk.project_id == project_id)
        .order_by(Chapter.order.asc(), TranslationChunk.chunk_index.asc())
    )
    rows = (await db.execute(stmt)).all()
    chunks = [row[0] for row in rows]
    active_map = await _resolve_active_texts(db, chunks)

    hits: list[SearchHit] = []
    total = 0
    for chk, chapter in rows:
        src = chk.source_text or ""
        tr = active_map.get(chk.id, "")
        in_src = scope in ("all", "source") and bool(matcher.search(src))
        in_tr = scope in ("all", "translated") and bool(matcher.search(tr))
        if not (in_src or in_tr):
            continue
        total += 1
        if len(hits) < limit:
            matched_in = "both" if (in_src and in_tr) else ("source" if in_src else "translated")
            hits.append(
                SearchHit(
                    chapter_id=chapter.id,
                    chapter_order=chapter.order,
                    chapter_title=chapter.title,
                    chunk_id=chk.id,
                    chunk_index=chk.chunk_index,
                    source_snippet=_build_snippet(src, q),
                    translated_snippet=_build_snippet(tr, q) if tr else None,
                    matched_in=matched_in,
                )
            )

    return SearchResponse(query=q, total=total, hits=hits)


@router.post("/terms/replace", response_model=TermReplaceResponse)
async def replace_terms_in_project(
    project_id: uuid.UUID,
    payload: TermReplaceRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_async_db),
):
    await require_project_owner(project_id, current_user, db)
    stmt = select(TranslationChunk).where(TranslationChunk.project_id == project_id)
    if payload.chapter_id:
        stmt = stmt.where(TranslationChunk.chapter_id == payload.chapter_id)
    if payload.chunk_id:
        stmt = stmt.where(TranslationChunk.id == payload.chunk_id)

    chunks = list((await db.execute(stmt)).scalars().all())
    active_map = await _resolve_active_texts(db, chunks)
    rev_repo = RevisionRepository(db)

    flags = 0 if payload.case_sensitive else re.IGNORECASE
    pattern = re.compile(re.escape(payload.find_text), flags)

    updated_chunks = 0
    total_replacements = 0
    for chk in chunks:
        current_text = active_map.get(chk.id, "")
        if not current_text:
            continue
        new_text, count = pattern.subn(payload.replace_text, current_text)
        if count > 0 and new_text != current_text:
            await rev_repo.create_revision(
                project_id=project_id,
                chapter_id=chk.chapter_id,
                chunk_id=chk.id,
                revised_text=new_text,
                editor_type="USER",
                editor_id=current_user.id,
                comment=f"Term replace: {payload.find_text} -> {payload.replace_text}",
            )
            updated_chunks += 1
            total_replacements += count

    if updated_chunks > 0:
        await db.commit()

    return TermReplaceResponse(
        updated_chunks=updated_chunks,
        total_replacements=total_replacements,
    )


@router.get("/reader-state", response_model=ReaderStatePayload)
async def get_reader_state(
    project_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_async_db),
):
    project = await require_project_owner(project_id, current_user, db)
    meta = project.epub_metadata or {}
    raw_state = meta.get("shiori_reader") if isinstance(meta, dict) else None
    if not isinstance(raw_state, dict):
        return ReaderStatePayload()
    return ReaderStatePayload.model_validate(raw_state)


@router.put("/reader-state", response_model=ReaderStatePayload)
async def update_reader_state(
    project_id: uuid.UUID,
    payload: ReaderStatePayload,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_async_db),
):
    project = await require_project_owner(project_id, current_user, db)
    meta = dict(project.epub_metadata) if isinstance(project.epub_metadata, dict) else {}
    meta["shiori_reader"] = payload.model_dump()
    project.epub_metadata = meta
    flag_modified(project, "epub_metadata")
    await db.commit()
    return payload


@router.get("/export")
async def export_translated_text(
    project_id: uuid.UUID,
    format: str = Query(default="md", pattern="^(txt|md|html)$"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_async_db),
):
    project = await require_project_owner(project_id, current_user, db)
    chapters = list(
        (
            await db.execute(
                select(Chapter)
                .where(Chapter.project_id == project_id)
                .order_by(Chapter.order.asc())
            )
        )
        .scalars()
        .all()
    )
    chunks = list(
        (
            await db.execute(
                select(TranslationChunk)
                .where(TranslationChunk.project_id == project_id)
                .order_by(TranslationChunk.chunk_index.asc())
            )
        )
        .scalars()
        .all()
    )
    active_map = await _resolve_active_texts(db, chunks)

    by_chapter: dict[uuid.UUID, list[TranslationChunk]] = {}
    for chk in chunks:
        by_chapter.setdefault(chk.chapter_id, []).append(chk)

    safe_name = re.sub(r"[^a-zA-Z0-9_-]+", "_", project.name or "novel").strip("_") or "novel"

    if format == "txt":
        parts = [f"{project.name}\n{'=' * len(project.name)}\n"]
        for ch in chapters:
            title = ch.title or f"Chapter {ch.order}"
            parts.append(f"\n{title}\n{'-' * len(title)}\n")
            for chk in by_chapter.get(ch.id, []):
                txt = active_map.get(chk.id) or chk.source_text
                if txt:
                    parts.append(txt.strip() + "\n")
        return Response(
            content="\n".join(parts),
            media_type="text/plain; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{safe_name}.txt"'},
        )

    if format == "md":
        parts = [f"# {project.name}\n"]
        for ch in chapters:
            title = ch.title or f"Chapter {ch.order}"
            parts.append(f"\n## {title}\n")
            for chk in by_chapter.get(ch.id, []):
                txt = active_map.get(chk.id) or chk.source_text
                if txt:
                    parts.append(txt.strip() + "\n")
        return Response(
            content="\n".join(parts),
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{safe_name}.md"'},
        )

    # Printable HTML (can be saved as PDF from browser)
    sections = []
    for ch in chapters:
        title = html.escape(ch.title or f"Chapter {ch.order}")
        paras = []
        for chk in by_chapter.get(ch.id, []):
            txt = active_map.get(chk.id) or chk.source_text
            if txt:
                for p in txt.strip().split("\n"):
                    if p.strip():
                        paras.append(f"<p>{html.escape(p.strip())}</p>")
        sections.append(f"<section class='chapter'><h2>{title}</h2>{''.join(paras)}</section>")

    doc = f"""<!DOCTYPE html>
<html lang="id">
<head>
<meta charset="utf-8" />
<title>{html.escape(project.name)}</title>
<style>
  body {{ font-family: Georgia, 'Times New Roman', serif; max-width: 720px; margin: 40px auto; padding: 0 24px; line-height: 1.8; color: #1a1a1a; }}
  h1 {{ text-align: center; margin-bottom: 48px; }}
  .chapter {{ page-break-before: always; margin-bottom: 48px; }}
  .chapter:first-of-type {{ page-break-before: auto; }}
  h2 {{ border-bottom: 1px solid #ddd; padding-bottom: 8px; margin-bottom: 24px; }}
  p {{ margin: 0 0 1em; text-align: justify; }}
</style>
</head>
<body>
  <h1>{html.escape(project.name)}</h1>
  {''.join(sections)}
</body>
</html>"""
    return Response(
        content=doc,
        media_type="text/html; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{safe_name}.html"'},
    )
