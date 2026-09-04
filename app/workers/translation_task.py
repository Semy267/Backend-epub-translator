from uuid import UUID
from app.core.celery_app import celery_app
from app.core.database_sync import SyncSessionLocal
from app.providers.factory import get_provider
from app.services.translation_service import TranslationService
from app.storage.local import LocalStorageBackend


@celery_app.task(
    bind=True,
    max_retries=1,
    name="translate_book_task",
    time_limit=7200,       # hard kill after 2 hours
    soft_time_limit=6900,  # SoftTimeLimitExceeded raised at ~1h55m for graceful cleanup
    acks_late=True,
)
def translate_book_task(self, job_id_str: str, run_id_str: str | None = None):
    job_id = UUID(job_id_str)
    run_id = UUID(run_id_str) if run_id_str else None
    provider = get_provider()
    storage = LocalStorageBackend()
    service = TranslationService(provider=provider, storage=storage)

    with SyncSessionLocal() as db:
        service.run_translation(job_id=job_id, run_id=run_id, db=db)

