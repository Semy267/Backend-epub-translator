import logging
import shutil
from datetime import datetime, timezone
from pathlib import Path
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from app.models.project import Project
from app.models.chapter import Chapter
from app.models.translation_chunk import TranslationChunk
from app.models.translation_job import TranslationJob
from app.models.glossary_entry import GlossaryEntry
from app.storage import get_storage_backend

logger = logging.getLogger(__name__)


class ProjectCleanupService:
    """
    Automated cleanup service for ephemeral Guest projects that have expired.
    Deletes filesystem artifacts, database records, and logs the purge.
    """

    @classmethod
    async def cleanup_expired_async(cls, session: AsyncSession) -> int:
        """Finds and deletes all expired projects asynchronously."""
        now = datetime.now(timezone.utc)
        stmt = select(Project).where(Project.expires_at.is_not(None), Project.expires_at <= now)
        result = await session.execute(stmt)
        expired_projects = list(result.scalars().all())

        if not expired_projects:
            return 0

        storage = get_storage_backend()
        expired_ids = [p.id for p in expired_projects]
        for p in expired_projects:
            logger.info("Purging expired guest project: id=%s title=%s (expired at %s)", p.id, p.name, p.expires_at)
            # 1. Cleanup storage files
            try:
                if p.source_file_path:
                    storage.delete(p.source_file_path)
                if p.output_file_path:
                    storage.delete(p.output_file_path)
                if getattr(p, "cover_image_path", None):
                    storage.delete(p.cover_image_path)
                if p.cache_dir_path and Path(p.cache_dir_path).exists():
                    shutil.rmtree(p.cache_dir_path, ignore_errors=True)
            except Exception as e:
                logger.warning("Error deleting files for expired project %s: %s", p.id, e)

        # 2. Bulk delete database records (relies on DB ON DELETE CASCADE; avoids AsyncSession lazy-load MissingGreenlet)
        await session.execute(delete(Project).where(Project.id.in_(expired_ids)))
        await session.commit()
        count = len(expired_ids)
        logger.info("Successfully cleaned up %d expired guest project(s).", count)
        return count

    @classmethod
    def cleanup_expired_sync(cls, session: Session) -> int:
        """Finds and deletes all expired projects synchronously (e.g. for Celery/cron)."""
        now = datetime.now(timezone.utc)
        stmt = select(Project).where(Project.expires_at.is_not(None), Project.expires_at <= now)
        expired_projects = list(session.execute(stmt).scalars().all())

        if not expired_projects:
            return 0

        storage = get_storage_backend()
        count = 0
        for p in expired_projects:
            logger.info("Purging expired guest project: id=%s title=%s", p.id, p.name)
            try:
                if p.source_file_path:
                    storage.delete(p.source_file_path)
                if p.output_file_path:
                    storage.delete(p.output_file_path)
                if getattr(p, "cover_image_path", None):
                    storage.delete(p.cover_image_path)
                if p.cache_dir_path and Path(p.cache_dir_path).exists():
                    shutil.rmtree(p.cache_dir_path, ignore_errors=True)
            except Exception as e:
                logger.warning("Error deleting files for project %s: %s", p.id, e)

            session.delete(p)
            count += 1

        session.commit()
        return count
