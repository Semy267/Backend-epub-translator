import ssl
from celery import Celery
from app.core.config import settings

extra_conf = {}
if settings.REDIS_URL.startswith("rediss://"):
    extra_conf["broker_use_ssl"] = {"ssl_cert_reqs": ssl.CERT_NONE}
    extra_conf["redis_backend_use_ssl"] = {"ssl_cert_reqs": ssl.CERT_NONE}

celery_app = Celery(
    "epub_translator",
    broker=settings.REDIS_URL,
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
    task_ignore_result=True,
    worker_enable_remote_control=False,
    worker_send_task_events=False,
    broker_connection_retry_on_startup=True,
    task_time_limit=7200,  # 2 hours max for long book translation
    **extra_conf,
)

