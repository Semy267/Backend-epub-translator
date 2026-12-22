import zipfile
import uuid
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID
from sqlalchemy import select, update
from sqlalchemy.orm import Session

import logging
from app.core.config import settings
from app.core.database_sync import SyncSessionLocal
from app.models.chapter import Chapter
from app.models.glossary_entry import GlossaryEntry
from app.models.project import Project
from app.models.translation_job import TranslationJob
from app.models.translation_run import TranslationRun
from app.models.chunk_revision import ChunkRevision
from app.models.notification_outbox import NotificationOutbox
from sqlalchemy import func
from app.providers.base import TranslationProvider

from app.storage.base import StorageBackend
from app.services.tm_service import TMService, compute_source_hash
from app.repositories.chunk_repository import ChunkRepository

logger = logging.getLogger(__name__)

import epub_translator
from epub_translator import SubmitKind


class CancellationRequestedError(Exception):
    pass


DEFAULT_NOVEL_INSTRUCTIONS = (
    "You are a professional literary novel translator. Translate into natural, fluent, "
    "expressive target-language prose (proper EYD/KBBI when translating into Indonesian), "
    "NOT stiff word-by-word or machine-like translation.\n"
    "Strict rules:\n"
    "1. DO NOT translate character names, personal names, or fictional place names—keep their original spelling unless explicitly overridden in the Glossary.\n"
    "2. Adapt dialogue, tone, honorifics, and pronouns naturally to fit character relationships (e.g. aku/kamu for peers, saya/Anda for formal contexts).\n"
    "3. Translate idioms, metaphors, and cultural expressions by their natural meaning rather than literally.\n"
    "4. Preserve narrative pacing, emotion, humor, and paragraph flow."
)


def build_user_prompt(
    custom_instructions: str | None,
    entries: list[GlossaryEntry],
    semantic_references: list[dict] | None = None,
    story_context: str | None = None,
) -> str | None:
    parts = [f"Translation Style & Literary Rules:\n{DEFAULT_NOVEL_INSTRUCTIONS}"]

    if story_context and story_context.strip():
        parts.append("Story Context & Character Tone:\n" + story_context.strip())

    enabled = [e for e in entries if e.enabled]
    if enabled:
        glossary_lines = []
        for e in enabled:
            desc = f" ({e.description})" if e.description else ""
            glossary_lines.append(f"- {e.source_term} → {e.target_term}{desc}")
        parts.append("Terminology / Glossary:\n" + "\n".join(glossary_lines))

    if semantic_references:
        ref_lines = []
        for ref in semantic_references:
            src = ref.get("source_text", "")
            tgt = ref.get("translated_text", "")
            ref_lines.append(f'- Source: "{src}"\n  Translation: "{tgt}"')
        parts.append(
            "Relevant Translation Memory References (Similar Context):\n"
            + "\n".join(ref_lines)
        )

    if custom_instructions and custom_instructions.strip():
        if enabled or semantic_references:
            parts.append("Custom Instructions:\n" + custom_instructions.strip())
        else:
            parts.append(custom_instructions.strip())

    return "\n\n".join(parts) if parts else None


def infer_stage(progress: float) -> str:
    if progress < 0.05:
        return "TOC & Metadata"
    elif progress < 0.95:
        return "Translating Chapters"
    else:
        return "Finalizing EPUB"


def merge_retranslated_epub_chapters(
    base_epub_path: Path,
    new_epub_path: Path,
    merged_output_path: Path,
    selected_chapter_paths: set[str],
) -> None:
    """
    Fast in-place zip merge: updates only the specified chapter XHTML files in the existing EPUB
    using newly translated files, leaving all other chapters, stylesheets, images, and TOC untouched.
    Executes in < 50ms without calling any LLM.
    """
    normalized_names = {Path(p).name for p in selected_chapter_paths}
    normalized_posix = {Path(p).as_posix() for p in selected_chapter_paths}

    with zipfile.ZipFile(base_epub_path, "r") as base_zip, \
         zipfile.ZipFile(new_epub_path, "r") as new_zip, \
         zipfile.ZipFile(merged_output_path, "w", zipfile.ZIP_DEFLATED) as out_zip:

        new_names = set(new_zip.namelist())
        for item in base_zip.infolist():
            filename = item.filename
            file_posix = Path(filename).as_posix()
            file_name = Path(filename).name

            is_selected = (
                filename in selected_chapter_paths
                or file_posix in normalized_posix
                or file_name in normalized_names
                or any(file_posix.endswith("/" + p.lstrip("/")) for p in normalized_posix)
            )

            if is_selected and filename in new_names:
                content = new_zip.read(filename)
                out_zip.writestr(item, content)
            else:
                content = base_zip.read(filename)
                out_zip.writestr(item, content)


class TranslationService:
    def __init__(self, provider: TranslationProvider | None = None, storage: StorageBackend | None = None):
        self._provider = provider
        from app.storage import get_storage_backend
        self._storage = storage or get_storage_backend()
        self._tm_service = TMService()
        from app.services.semantic_tm_service import SemanticTMService
        self._semantic_tm_service = SemanticTMService()
        self._chunk_repo = ChunkRepository()

    def _auto_extract_glossary(
        self,
        project_id: UUID,
        source_path: Path,
        source_language: str,
        target_language: str,
        llm,
        max_sample_chars: int = 8000,
    ) -> list[GlossaryEntry]:
        """Automatically extracts character names & key terms when a project's glossary is empty."""
        try:
            from app.extraction.character_extractor import (
                CHARACTER_EXTRACTION_PROMPT,
                parse_character_response,
            )
            from app.extraction.extraction_service import clean_html_to_text
            from app.extraction.glossary_extractor import (
                GLOSSARY_EXTRACTION_PROMPT,
                parse_glossary_response,
            )
            from app.services.epub_service import EpubParser

            with SyncSessionLocal() as session:
                chapters = list(
                    session.execute(
                        select(Chapter)
                        .where(Chapter.project_id == project_id)
                        .order_by(Chapter.order.asc())
                        .limit(5)
                    )
                    .scalars()
                    .all()
                )

            parser = EpubParser()
            sample_parts: list[str] = []
            total_len = 0
            for ch in chapters:
                html = parser.extract_chapter_html(source_path, ch.source_identifier)
                if not html:
                    continue
                cleaned = clean_html_to_text(html)
                if not cleaned:
                    continue
                remaining = max_sample_chars - total_len
                if remaining <= 0:
                    break
                sample_parts.append(cleaned[:remaining])
                total_len += min(len(cleaned), remaining)

            sample_text = "\n\n".join(sample_parts).strip()
            if not sample_text:
                return []

            extracted_items: list[tuple[str, str, str]] = []

            char_prompt = CHARACTER_EXTRACTION_PROMPT.format(
                source_language=source_language,
                target_language=target_language,
                sample_text=sample_text,
            )
            raw_chars = llm.request(char_prompt)
            for item in parse_character_response(raw_chars):
                name = (item.get("name") or "").strip()
                target = (item.get("suggested_translation") or name).strip()
                if name:
                    extracted_items.append((name, target, "Auto-extracted character"))

            gloss_prompt = GLOSSARY_EXTRACTION_PROMPT.format(
                source_language=source_language,
                target_language=target_language,
                sample_text=sample_text,
            )
            raw_gloss = llm.request(gloss_prompt)
            for item in parse_glossary_response(raw_gloss):
                src = (item.get("source_term") or "").strip()
                tgt = (item.get("suggested_translation") or "").strip()
                if src and tgt:
                    extracted_items.append((src, tgt, item.get("category") or "Auto-extracted term"))

            if not extracted_items:
                return []

            seen: set[str] = set()
            with SyncSessionLocal() as session:
                for src, tgt, desc in extracted_items:
                    key = src.lower()
                    if key in seen:
                        continue
                    seen.add(key)
                    session.add(
                        GlossaryEntry(
                            project_id=project_id,
                            source_term=src,
                            target_term=tgt,
                            description=desc,
                            enabled=True,
                        )
                    )
                session.commit()
                return list(
                    session.execute(
                        select(GlossaryEntry).where(GlossaryEntry.project_id == project_id)
                    )
                    .scalars()
                    .all()
                )
        except Exception as exc:
            logger.warning("Auto-glossary extraction skipped for project %s: %s", project_id, exc)
            return []

    def _auto_generate_story_context(
        self,
        project_id: UUID,
        source_path: Path,
        source_language: str,
        target_language: str,
        llm,
        max_sample_chars: int = 10000,
    ) -> str | None:
        """Reads representative early/middle chapters once to build a concise Story Bible."""
        try:
            from app.extraction.extraction_service import clean_html_to_text
            from app.services.epub_service import EpubParser

            with SyncSessionLocal() as session:
                chapters = list(
                    session.execute(
                        select(Chapter)
                        .where(Chapter.project_id == project_id)
                        .order_by(Chapter.order.asc())
                    )
                    .scalars()
                    .all()
                )

            if not chapters:
                return None

            # Pick first 3 chapters + 1 middle chapter for broader story awareness
            picked = list(chapters[:3])
            if len(chapters) > 5:
                mid = chapters[len(chapters) // 2]
                if mid not in picked:
                    picked.append(mid)

            parser = EpubParser()
            sample_parts: list[str] = []
            total_len = 0
            per_ch_budget = max(1500, max_sample_chars // max(1, len(picked)))

            for ch in picked:
                html = parser.extract_chapter_html(source_path, ch.source_identifier)
                if not html:
                    continue
                cleaned = clean_html_to_text(html)
                if not cleaned:
                    continue
                snippet = cleaned[:per_ch_budget]
                remaining = max_sample_chars - total_len
                if remaining <= 0:
                    break
                sample_parts.append(f"[{ch.title or f'Chapter {ch.order}'}]\n{snippet[:remaining]}")
                total_len += min(len(snippet), remaining)

            sample_text = "\n\n".join(sample_parts).strip()
            if not sample_text:
                return None

            analysis_prompt = (
                f"You are preparing to translate a novel from {source_language} to {target_language}.\n"
                "Read the following excerpts and write a concise Story Bible (under 250 words) in English/Indonesian covering ONLY:\n"
                "1. Genre & Narrative Tone (e.g., whimsical fantasy, dark thriller, casual light novel).\n"
                "2. Main Characters & Speech/Pronoun Rules (who uses casual aku/kamu vs formal saya/Anda/Yang Mulia).\n"
                "3. Core Setting & Plot Context so dialogue and idioms are translated naturally.\n"
                "Do NOT include spoilers or meta commentary. Output plain concise bullet points.\n\n"
                f"Excerpts:\n{sample_text}"
            )
            generated = (llm.request(analysis_prompt) or "").strip()
            if not generated:
                return None

            with SyncSessionLocal() as session:
                session.execute(
                    update(Project)
                    .where(Project.id == project_id)
                    .values(story_context=generated)
                )
                session.commit()
            return generated
        except Exception as exc:
            logger.warning("Auto story context generation skipped for project %s: %s", project_id, exc)
            return None

    def run_translation(self, job_id: UUID, run_id: UUID | None = None, db: Session | None = None) -> None:
        with SyncSessionLocal() as session:
            job = session.execute(select(TranslationJob).where(TranslationJob.id == job_id)).scalar_one_or_none()
            if not job:
                return

            if run_id is None and job.run_id:
                run_id = job.run_id

            run = None
            if run_id:
                run = session.execute(select(TranslationRun).where(TranslationRun.id == run_id)).scalar_one_or_none()
                if run:
                    run.status = "RUNNING"
                    run.job_id = job.id
                    session.commit()

            project = session.execute(select(Project).where(Project.id == job.project_id)).scalar_one_or_none()
            if not project or not project.source_file_path:
                job.status = "FAILED"
                job.error_message = "Project source file is missing"
                if run:
                    run.status = "FAILED"
                session.commit()
                return

            # Update job and project status to TRANSLATING
            job.status = "TRANSLATING"
            job.started_at = datetime.now(timezone.utc)
            job.progress = 0.0
            job.current_stage = "Translating Chapters" if (run and run.type in ["RETRANSLATE", "RETRY"]) else "TOC & Metadata"
            project.status = "TRANSLATING"
            session.commit()

            # Resolve project-level provider (BYOK or custom provider if configured)
            from app.providers.factory import get_provider_for_project
            active_provider = self._provider or get_provider_for_project(project)

            # Extract scalar values needed during translation
            project_id = project.id
            source_language = project.source_language
            target_language = project.target_language
            global_tm_enabled = project.global_tm_enabled
            translate_illustrations = bool(getattr(project, "translate_illustrations", False))
            submit_kind_str = project.submit_kind
            custom_instructions = project.custom_instructions
            story_context = getattr(project, "story_context", None)
            source_file_path_str = project.source_file_path
            cache_dir_path_str = project.cache_dir_path

            chapters = list(
                session.execute(
                    select(Chapter)
                    .where(Chapter.project_id == project_id)
                    .order_by(Chapter.order)
                ).scalars().all()
            )
            chapter_id_map = {ch.source_identifier: ch.id for ch in chapters}
            chapter_list_ids = [ch.id for ch in chapters]

            # Run configuration
            ignore_tm = run.ignore_tm if run else False
            use_glossary = run.use_glossary if run else True
            use_previous_as_input = run.use_previous_as_input if run else False
            run_type = run.type if run else "INITIAL"

            # Determine selected chapter paths
            selected_chapter_paths: set[str] | None = None
            if run and run.selected_chapter_ids:
                sel_ids = {str(cid) for cid in run.selected_chapter_ids}
                selected_chapters = [ch for ch in chapters if str(ch.id) in sel_ids]
                selected_chapter_paths = {ch.source_identifier for ch in selected_chapters}
            elif run and run.type == "RETRY":
                failed_chapters = [ch for ch in chapters if ch.status in ["FAILED", "REFUSED"]]
                if failed_chapters:
                    selected_chapter_paths = {ch.source_identifier for ch in failed_chapters}

            # Build user prompt
            prompt_instructions = custom_instructions or ""
            if run and run.custom_instructions:
                prompt_instructions = f"{prompt_instructions}\n{run.custom_instructions}".strip()
            if use_previous_as_input:
                prompt_instructions = f"{prompt_instructions}\nNote: Use the previous translation context to refine and improve accuracy.".strip()

            entries = []
            if use_glossary:
                entries = list(
                    session.execute(select(GlossaryEntry).where(GlossaryEntry.project_id == project_id)).scalars().all()
                )
            user_prompt = build_user_prompt(
                prompt_instructions if prompt_instructions else None,
                entries,
                story_context=story_context,
            )

        cache_path = None if ignore_tm else (Path(cache_dir_path_str) if cache_dir_path_str else None)
        llm = active_provider.create_llm(cache_path=cache_path)

        source_path = self._storage.get_path(source_file_path_str)
        temp_output_path = self._storage.get_temp_path(project_id)

        if not story_context:
            story_context = self._auto_generate_story_context(
                project_id=project_id,
                source_path=source_path,
                source_language=source_language,
                target_language=target_language,
                llm=llm,
            )

        if use_glossary and not entries:
            entries = self._auto_extract_glossary(
                project_id=project_id,
                source_path=source_path,
                source_language=source_language,
                target_language=target_language,
                llm=llm,
            )

        user_prompt = build_user_prompt(
            prompt_instructions if prompt_instructions else None,
            entries,
            story_context=story_context,
        )

        # Track TM hits for chunk recording and guest demo character limits
        tm_hits_tracker: set[str] = set()
        is_guest_project = bool(getattr(project, "is_guest", False))
        guest_char_count = [0]

        def tm_lookup(source_text: str) -> str | None:
            # Enforce character limit for portfolio guest demo
            if is_guest_project and guest_char_count[0] >= settings.GUEST_TRANSLATION_CHAR_LIMIT:
                # Keep remaining text intact in original language without consuming LLM quota
                return source_text

            if ignore_tm:
                return None
            source_hash = compute_source_hash(source_text)
            with SyncSessionLocal() as session:
                res = self._tm_service.lookup(
                    session,
                    project_id=project_id,
                    source_language=source_language,
                    target_language=target_language,
                    source_text=source_text,
                    global_tm_enabled=global_tm_enabled,
                )
                if res is not None:
                    tm_hits_tracker.add(source_hash)
                return res


        def on_chunk_complete(chapter_key: str, chunk_idx: int, source_text: str, translated_text: str):
            if is_guest_project:
                guest_char_count[0] += len(source_text)
            source_hash = compute_source_hash(source_text)
            is_tm_hit = source_hash in tm_hits_tracker

            with SyncSessionLocal() as session:
                target_chapter_id = chapter_id_map.get(chapter_key)
                if not target_chapter_id and chapter_list_ids:
                    ch_num = min(chunk_idx // 10, len(chapter_list_ids) - 1)
                    target_chapter_id = chapter_list_ids[ch_num]

                from app.services.quality_checker import verify_chunk_integrity
                quality_status, quality_issues = verify_chunk_integrity(source_text, translated_text)
                chunk_status = "FAILED" if quality_status == "FAIL" else "COMPLETED"
                failure_reason = "INTEGRITY_FAIL" if quality_status == "FAIL" else None

                has_rev = False
                if target_chapter_id:
                    stored = self._chunk_repo.get_by_identity(session, project_id, target_chapter_id, chunk_idx)
                    if stored:
                        if stored.status == "COMPLETED" and stored.source_hash != source_hash:
                            self._chunk_repo.mark_conflict(session, stored.id)

                        # Non-destructive historical preservation
                        if stored.translated_text and stored.translated_text != translated_text:
                            max_rev = session.execute(
                                select(func.max(ChunkRevision.revision_number))
                                .where(ChunkRevision.chunk_id == stored.id)
                            ).scalar_one_or_none() or 0
                            rev = ChunkRevision(
                                project_id=project_id,
                                chapter_id=target_chapter_id,
                                chunk_id=stored.id,
                                run_id=run_id,
                                revision_number=max_rev + 1,
                                previous_text=stored.translated_text,
                                revised_text=translated_text,
                                editor_type="AI_RETRANSLATE" if run_type == "RETRANSLATE" else "AI_RUN",
                                comment=f"Run {run_id} ({run_type})" if run_id else "Translation run",
                            )
                            session.add(rev)
                            session.commit()
                            has_rev = True

                    self._chunk_repo.upsert_chunk(
                        session,
                        project_id=project_id,
                        chapter_id=target_chapter_id,
                        chunk_index=chunk_idx,
                        source_hash=source_hash,
                        source_text=source_text,
                        translated_text=translated_text if chunk_status == "COMPLETED" else None,
                        status=chunk_status,
                        job_id=job_id,
                        translation_run_id=run_id,
                        has_revisions=has_rev or (stored.has_revisions if stored else False),
                        force_update=True if (run and run.type in ["RETRANSLATE", "RETRY"]) else False,
                        input_tokens=0 if is_tm_hit else 100,
                        cached_input_tokens=0,
                        output_tokens=len(translated_text.split()),
                        tm_hit=is_tm_hit,
                        quality_status=quality_status,
                        quality_issues=quality_issues,
                        raw_response=translated_text,
                        failure_reason=failure_reason,
                    )

                    if target_chapter_id:
                        ch = session.execute(select(Chapter).where(Chapter.id == target_chapter_id)).scalar_one_or_none()
                        if ch and ch.status not in ["COMPLETED", "FAILED"]:
                            ch.status = "TRANSLATING"
                            session.commit()

                if chunk_status == "COMPLETED" and not (is_guest_project and guest_char_count[0] >= settings.GUEST_TRANSLATION_CHAR_LIMIT):
                    self._tm_service.save(
                        session,
                        project_id=project_id,
                        source_language=source_language,
                        target_language=target_language,
                        source_text=source_text,
                        translated_text=translated_text,
                    )
                    try:
                        self._semantic_tm_service.save_semantic_entry(
                            session,
                            project_id=project_id,
                            source_language=source_language,
                            target_language=target_language,
                            source_text=source_text,
                            translated_text=translated_text,
                        )
                    except Exception as e:
                        logger.warning("Failed to record semantic embedding: %s", e)

        def on_chunk_refused(chapter_key: str, chunk_idx: int, source_text: str, raw_response: str, reason: str):
            """Rule 5: Refusal Safety — Never persist refusal text, mark as REFUSED."""
            source_hash = compute_source_hash(source_text)
            with SyncSessionLocal() as session:
                target_chapter_id = chapter_id_map.get(chapter_key)
                if not target_chapter_id and chapter_list_ids:
                    ch_num = min(chunk_idx // 10, len(chapter_list_ids) - 1)
                    target_chapter_id = chapter_list_ids[ch_num]

                if target_chapter_id:
                    self._chunk_repo.upsert_chunk(
                        session,
                        project_id=project_id,
                        chapter_id=target_chapter_id,
                        chunk_index=chunk_idx,
                        source_hash=source_hash,
                        source_text=source_text,
                        translated_text=None,  # Do not store refusal as translated content
                        status="REFUSED",
                        job_id=job_id,
                        translation_run_id=run_id,
                        force_update=True if (run and run.type in ["RETRANSLATE", "RETRY"]) else False,
                        input_tokens=100,
                        cached_input_tokens=0,
                        output_tokens=len(raw_response.split()),
                        tm_hit=False,
                        quality_status="FAIL",
                        quality_issues=[{"code": "MODEL_REFUSAL", "severity": "FAIL", "message": reason}],
                        raw_response=raw_response,
                        failure_reason="MODEL_REFUSAL",
                    )

        def on_chapter_complete(chapter_path: str, chapter_idx: int):
            with SyncSessionLocal() as session:
                target_chapter_id = chapter_id_map.get(chapter_path)
                if not target_chapter_id and chapter_idx < len(chapter_list_ids):
                    target_chapter_id = chapter_list_ids[chapter_idx]

                if target_chapter_id:
                    ch = session.execute(select(Chapter).where(Chapter.id == target_chapter_id)).scalar_one_or_none()
                    if ch:
                        ch.status = "COMPLETED"
                        ch.completed_at = datetime.now(timezone.utc)
                        session.commit()

        def on_progress(progress: float):
            stage = infer_stage(progress)
            with SyncSessionLocal() as session:
                current_ch = session.execute(
                    select(Chapter).where(Chapter.project_id == project_id, Chapter.status == "TRANSLATING").order_by(Chapter.order.asc()).limit(1)
                ).scalar_one_or_none()
                if current_ch and current_ch.title:
                    stage = f"Translating Chapter {current_ch.order}: {current_ch.title}"
                elif current_ch:
                    stage = f"Translating Chapter {current_ch.order}"

                session.execute(
                    update(TranslationJob)
                    .where(TranslationJob.id == job_id)
                    .values(
                        progress=progress,
                        current_stage=stage,
                        input_tokens=llm.input_tokens,
                        output_tokens=llm.output_tokens,
                        cached_tokens=llm.input_cache_tokens,
                        updated_at=datetime.now(timezone.utc),
                    )
                )
                if run_id:
                    session.execute(
                        update(TranslationRun)
                        .where(TranslationRun.id == run_id)
                        .values(
                            input_tokens=llm.input_tokens,
                            output_tokens=llm.output_tokens,
                            cached_tokens=llm.input_cache_tokens,
                        )
                    )
                session.commit()

                current_job = session.execute(select(TranslationJob).where(TranslationJob.id == job_id)).scalar_one_or_none()
                if current_job and current_job.status == "CANCEL_REQUESTED":
                    raise CancellationRequestedError()

        try:
            submit_kind = SubmitKind[submit_kind_str] if submit_kind_str in SubmitKind.__members__ else SubmitKind.REPLACE
            effective_concurrency = (
                1
                if active_provider.__class__.__name__ == "QwenNvidiaProvider"
                else settings.TRANSLATION_CONCURRENCY
            )

            epub_translator.translate(
                source_path=source_path,
                target_path=temp_output_path,
                target_language=target_language,
                submit=submit_kind,
                llm=llm,
                user_prompt=user_prompt,
                max_retries=settings.TRANSLATION_MAX_RETRIES,
                max_group_tokens=settings.TRANSLATION_MAX_GROUP_TOKENS,
                concurrency=effective_concurrency,
                on_progress=on_progress,
                tm_lookup=tm_lookup,
                on_chunk_complete=on_chunk_complete,
                on_chunk_refused=on_chunk_refused,
                on_chapter_complete=on_chapter_complete,
                preserve_original_on_refusal=True,
                selected_chapter_paths=selected_chapter_paths,
            )
        except CancellationRequestedError:
            if temp_output_path.exists():
                temp_output_path.unlink()
            with SyncSessionLocal() as session:
                now_cancel = datetime.now(timezone.utc)
                session.execute(
                    update(TranslationJob)
                    .where(TranslationJob.id == job_id)
                    .values(
                        status="CANCELLED",
                        completed_at=now_cancel,
                        updated_at=now_cancel,
                    )
                )
                session.execute(
                    update(Project)
                    .where(Project.id == project_id)
                    .values(status="READY", updated_at=now_cancel)
                )
                if run_id:
                    session.execute(
                        update(TranslationRun)
                        .where(TranslationRun.id == run_id)
                        .values(status="CANCELLED", completed_at=now_cancel)
                    )
                session.commit()
            return
        except Exception as e:
            if temp_output_path.exists():
                temp_output_path.unlink()
            err_msg = str(e)
            outbox_id = None
            now_err = datetime.now(timezone.utc)
            with SyncSessionLocal() as session:
                session.execute(
                    update(TranslationJob)
                    .where(TranslationJob.id == job_id)
                    .values(
                        status="FAILED",
                        error_message=err_msg,
                        completed_at=now_err,
                        updated_at=now_err,
                    )
                )
                session.execute(
                    update(Project)
                    .where(Project.id == project_id)
                    .values(status="FAILED", updated_at=now_err)
                )
                if run_id:
                    session.execute(
                        update(TranslationRun)
                        .where(TranslationRun.id == run_id)
                        .values(status="FAILED", completed_at=now_err)
                    )

                # Atomically record failure event in Notification Outbox
                current_job = session.execute(select(TranslationJob).where(TranslationJob.id == job_id)).scalar_one_or_none()
                prog = current_job.progress if current_job else 0.0
                outbox_entry = NotificationOutbox(
                    event_type="JOB_FAILED",
                    aggregate_type="translation_job",
                    aggregate_id=job_id,
                    payload={
                        "project_id": str(project_id),
                        "project_name": project.name if project else "Novel",
                        "stage": infer_stage(prog),
                        "progress": prog,
                        "error_message": err_msg,
                    },
                    status="PENDING",
                )
                session.add(outbox_entry)
                session.commit()
                outbox_id = str(outbox_entry.id)

            # Trigger async notification worker (failure will NEVER fail the job)
            if outbox_id:
                try:
                    from app.workers.notification_worker import process_notification_outbox
                    process_notification_outbox.delay(outbox_id)
                except Exception as task_exc:
                    logger.warning("Failed to trigger outbox worker: %s", task_exc)
            return

        # Assemble final EPUB without redundant LLM calls
        final_output_path = None
        if selected_chapter_paths is not None and project and project.output_file_path:
            existing_output_path = self._storage.get_path(project.output_file_path)
            if existing_output_path.exists():
                logger.info(
                    "Merging %d re-translated chapters into existing EPUB for project %s",
                    len(selected_chapter_paths),
                    project_id,
                )
                merged_temp = self._storage.get_temp_path(uuid.uuid4())
                try:
                    merge_retranslated_epub_chapters(
                        base_epub_path=existing_output_path,
                        new_epub_path=temp_output_path,
                        merged_output_path=merged_temp,
                        selected_chapter_paths=selected_chapter_paths,
                    )
                    final_output_path = self._storage.save_output(project_id, merged_temp)
                except Exception as merge_err:
                    logger.warning("Fast zip merge failed, falling back to temp output: %s", merge_err)
                    final_output_path = self._storage.save_output(project_id, temp_output_path)
                finally:
                    if merged_temp.exists():
                        merged_temp.unlink()
            else:
                final_output_path = self._storage.save_output(project_id, temp_output_path)
        else:
            final_output_path = self._storage.save_output(project_id, temp_output_path)

        if temp_output_path.exists():
            temp_output_path.unlink()

        if translate_illustrations and not is_guest_project:
            try:
                import asyncio
                import json
                from app.services.image_tr_service import (
                    compose_translated_image,
                    detect_and_translate_image,
                    get_image_tr_dir,
                    image_key,
                    list_epub_images,
                    read_epub_image_bytes,
                )

                imgs = list_epub_images(source_path, str(project_id))[:30]
                glossary_terms = [(e.source_term, e.target_term) for e in entries if e.enabled]
                tr_dir = get_image_tr_dir(str(project_id))

                async def _run_all_images():
                    for img in imgs:
                        try:
                            raw_bytes, mime = read_epub_image_bytes(source_path, img["path"])
                            blocks = await detect_and_translate_image(
                                project=project,
                                img_bytes=raw_bytes,
                                mime=mime,
                                glossary_terms=glossary_terms,
                            )
                            translatable = [b for b in blocks if not b.get("decorative")]
                            out_name = ""
                            if translatable:
                                rendered_bytes, out_ext = compose_translated_image(raw_bytes, blocks)
                                out_name = f"{image_key(img['path'])}{out_ext}"
                                (tr_dir / out_name).write_bytes(rendered_bytes)
                            (tr_dir / f"{image_key(img['path'])}.json").write_text(
                                json.dumps({"path": img["path"], "blocks": blocks, "translated_file": out_name}, ensure_ascii=False),
                                encoding="utf-8",
                            )
                        except Exception as img_exc:
                            logger.warning("Auto illustration translation failed for %s: %s", img.get("path"), img_exc)

                if imgs:
                    asyncio.run(_run_all_images())
            except Exception as outer_img_exc:
                logger.warning("Auto illustration translation skipped for project %s: %s", project_id, outer_img_exc)

        now_utc = datetime.now(timezone.utc)
        outbox_id = None
        with SyncSessionLocal() as session:
            session.execute(
                update(Project)
                .where(Project.id == project_id)
                .values(
                    output_file_path=final_output_path,
                    status="COMPLETED",
                    updated_at=now_utc,
                )
            )
            session.execute(
                update(TranslationJob)
                .where(TranslationJob.id == job_id)
                .values(
                    status="COMPLETED",
                    progress=1.0,
                    current_stage="Completed",
                    input_tokens=llm.input_tokens,
                    output_tokens=llm.output_tokens,
                    cached_tokens=llm.input_cache_tokens,
                    completed_at=now_utc,
                    updated_at=now_utc,
                )
            )
            if run_id:
                session.execute(
                    update(TranslationRun)
                    .where(TranslationRun.id == run_id)
                    .values(
                        status="COMPLETED",
                        completed_at=now_utc,
                        input_tokens=llm.input_tokens,
                        output_tokens=llm.output_tokens,
                        cached_tokens=llm.input_cache_tokens,
                    )
                )

            # Calculate duration
            started = job.started_at if job and job.started_at else now_utc
            duration = (now_utc - started).total_seconds() if started else None

            # Atomically record success event in Notification Outbox
            outbox_entry = NotificationOutbox(
                event_type="JOB_COMPLETED",
                aggregate_type="translation_job",
                aggregate_id=job_id,
                payload={
                    "project_id": str(project_id),
                    "project_name": project.name if project else "Novel",
                    "duration_seconds": duration,
                    "chapters_count": len(chapters),
                    "input_tokens": llm.input_tokens,
                    "output_tokens": llm.output_tokens,
                    "cached_tokens": llm.input_cache_tokens,
                },
                status="PENDING",
            )
            session.add(outbox_entry)
            session.commit()
            outbox_id = str(outbox_entry.id)

        # Trigger async notification worker (failure will NEVER fail the job)
        if outbox_id:
            try:
                from app.workers.notification_worker import process_notification_outbox
                process_notification_outbox.delay(outbox_id)
            except Exception as task_exc:
                logger.warning("Failed to trigger outbox worker: %s", task_exc)


