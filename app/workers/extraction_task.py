import logging
from uuid import UUID
from app.core.celery_app import celery_app
from app.core.database_sync import SyncSessionLocal
from app.extraction.extraction_service import ExtractionService

logger = logging.getLogger(__name__)


@celery_app.task(name="extract_entities_task", max_retries=1, time_limit=300)
def extract_entities_task(run_id_str: str):
    run_id = UUID(run_id_str)
    service = ExtractionService()
    with SyncSessionLocal() as db:
        service.execute_extraction(db, run_id)
