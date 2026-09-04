from celery import Celery
from app.core.config import settings

celery_app = Celery(
    "epub_translator",
    broker=settings.REDIS_URL,
    backend=settings.REDIS_URL,
    include=[
        "app.workers.translation_task",
        "app.workers.notification_worker",
        "app.workers.extraction_task",
    ],
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    task_time_limit=7200,  # 2 hours max for long book translation
)
