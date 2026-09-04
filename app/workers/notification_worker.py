import logging
from datetime import datetime, timezone, timedelta
from uuid import UUID
from sqlalchemy import select
from app.core.celery_app import celery_app
from app.core.database_sync import SyncSessionLocal
from app.models.notification_outbox import NotificationOutbox
from app.notifications.dispatcher import default_dispatcher

logger = logging.getLogger(__name__)


@celery_app.task(name="process_notification_outbox", max_retries=1)
def process_notification_outbox(outbox_id_str: str | None = None):
    """
    Processes notification outbox records asynchronously and idempotently.
    Can process a single outbox entry or a batch of pending entries.
    """
    now = datetime.now(timezone.utc)
    with SyncSessionLocal() as session:
        if outbox_id_str:
            records = list(
                session.execute(
                    select(NotificationOutbox).where(NotificationOutbox.id == UUID(outbox_id_str))
                ).scalars().all()
            )
        else:
            records = list(
                session.execute(
                    select(NotificationOutbox)
                    .where(
                        NotificationOutbox.status == "PENDING",
                        NotificationOutbox.available_at <= now,
                    )
                    .order_by(NotificationOutbox.created_at.asc())
                    .limit(10)
                ).scalars().all()
            )

        for record in records:
            if record.status in ("SENT", "FAILED"):
                continue

            record.status = "PROCESSING"
            record.attempt_count += 1
            session.commit()

            results = default_dispatcher.dispatch_sync(record.event_type, record.payload)
            success = any(results.values()) if results else False

            if success:
                record.status = "SENT"
                record.processed_at = datetime.now(timezone.utc)
                record.error_log = None
                logger.info("Outbox record %s (%s) marked SENT", record.id, record.event_type)
            else:
                if record.attempt_count >= 5:
                    record.status = "FAILED"
                    record.error_log = f"Failed after {record.attempt_count} attempts: {results}"
                    logger.warning("Outbox record %s marked FAILED after max retries", record.id)
                else:
                    record.status = "PENDING"
                    backoff_secs = (2 ** record.attempt_count) * 15
                    record.available_at = datetime.now(timezone.utc) + timedelta(seconds=backoff_secs)
                    record.error_log = f"Attempt {record.attempt_count} failed: {results}"
                    logger.info("Outbox record %s rescheduled with %ds backoff", record.id, backoff_secs)

            session.commit()
