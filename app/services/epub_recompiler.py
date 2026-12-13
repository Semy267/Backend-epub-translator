import logging
import uuid
from pathlib import Path
from sqlalchemy import select
from app.core.config import settings
from app.core.database_sync import SyncSessionLocal
from app.models.project import Project
from app.models.chapter import Chapter
from app.models.translation_chunk import TranslationChunk
from app.models.chunk_revision import ChunkRevision
from app.providers.factory import get_provider_for_project
from app.storage import StorageBackend, get_storage_backend
from epub_translator.xml_translator.submitter import SubmitKind
from app.services.tm_service import compute_source_hash
import epub_translator

logger = logging.getLogger(__name__)


class EpubRecompiler:
    """
    Deterministic EPUB Recompiler.
    Reassembles the translated EPUB from active chunks and human post-editing revisions.
    Guarantees 0 translation tokens spent by supplying active texts via TM lookup.
    """

    def __init__(self, storage: StorageBackend | None = None):
        self.storage = storage or get_storage_backend()

    def recompile(self, project_id: uuid.UUID) -> str:
        with SyncSessionLocal() as session:
            project = session.execute(
                select(Project).where(Project.id == project_id)
            ).scalar_one_or_none()

            if not project:
                raise ValueError(f"Project {project_id} not found")

            if not project.source_file_path:
                raise ValueError(f"Project {project_id} has no source EPUB file uploaded")

            # Load all chunks for project
            chunks = session.execute(
                select(TranslationChunk)
                .where(TranslationChunk.project_id == project_id)
            ).scalars().all()

            if not chunks:
                raise ValueError(f"No translation chunks found for project {project_id}")

            # Build map of source_hash -> active_text
            active_text_map: dict[str, str] = {}
            for chk in chunks:
                active_text = chk.translated_text
                if chk.has_revisions:
                    latest_rev = session.execute(
                        select(ChunkRevision)
                        .where(ChunkRevision.chunk_id == chk.id)
                        .order_by(ChunkRevision.revision_number.desc())
                        .limit(1)
                    ).scalar_one_or_none()
                    if latest_rev:
                        active_text = latest_rev.revised_text

                if active_text is None or chk.status == "REFUSED":
                    active_text = chk.source_text

                active_text_map[chk.source_hash] = active_text

            source_file_path_str = project.source_file_path
            target_language = project.target_language
            submit_kind_str = project.submit_kind
            cache_dir_path_str = project.cache_dir_path

            provider = get_provider_for_project(project)

        source_path = self.storage.get_path(source_file_path_str)
        temp_output_path = self.storage.get_temp_path(project_id)
        cache_path = Path(cache_dir_path_str) if cache_dir_path_str else None

        llm = provider.create_llm(cache_path=cache_path)

        def recompile_tm_lookup(source_text: str) -> str:
            sh = compute_source_hash(source_text)
            return active_text_map.get(sh, source_text)

        submit_kind = (
            SubmitKind[submit_kind_str]
            if submit_kind_str in SubmitKind.__members__
            else SubmitKind.REPLACE
        )

        logger.info("Starting deterministic EPUB recompilation for project %s", project_id)

        epub_translator.translate(
            source_path=source_path,
            target_path=temp_output_path,
            target_language=target_language,
            submit=submit_kind,
            llm=llm,
            tm_lookup=recompile_tm_lookup,
            preserve_original_on_refusal=True,
        )

        # Save compiled EPUB permanently
        final_rel_path = self.storage.save_output(project_id, temp_output_path)
        if temp_output_path.exists():
            temp_output_path.unlink()

        with SyncSessionLocal() as session:
            proj = session.execute(
                select(Project).where(Project.id == project_id)
            ).scalar_one_or_none()
            if proj:
                proj.output_file_path = final_rel_path
                session.commit()

        logger.info("Recompilation complete for project %s -> %s", project_id, final_rel_path)
        return final_rel_path
