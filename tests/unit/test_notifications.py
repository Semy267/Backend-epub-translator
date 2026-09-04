import asyncio
import uuid
from unittest.mock import patch, MagicMock
from app.notifications.templates import render_telegram_message, format_duration
from app.notifications.telegram import TelegramNotifier
from app.notifications.dispatcher import NotificationDispatcher
from app.notifications.base import NotificationProvider
from app.models.notification_outbox import NotificationOutbox


def test_format_duration():
    assert format_duration(None) == "N/A"
    assert format_duration(-5) == "N/A"
    assert format_duration(45) == "45s"
    assert format_duration(125) == "2m 5s"
    assert format_duration(3665) == "1h 1m 5s"


def test_render_telegram_message_completed():
    payload = {
        "project_name": "Re:Zero <Volume 1>",
        "duration_seconds": 150,
        "chapters_count": 12,
        "input_tokens": 50000,
        "output_tokens": 42000,
        "estimated_cost": 0.0163,
    }
    msg = render_telegram_message("JOB_COMPLETED", payload)
    assert "Translation Completed!" in msg
    assert "Re:Zero &lt;Volume 1&gt;" in msg
    assert "2m 30s" in msg
    assert "12 chapters" in msg
    assert "50,000" in msg
    assert "42,000" in msg
    assert "$0.0163" in msg


def test_render_telegram_message_failed():
    payload = {
        "project_name": "Overlord",
        "stage": "Translating Chapters",
        "progress": 0.754,
        "error_message": "Rate limit exceeded (HTTP 429)",
    }
    msg = render_telegram_message("JOB_FAILED", payload)
    assert "Job Failed!" in msg
    assert "Overlord" in msg
    assert "75.4%" in msg
    assert "Rate limit exceeded (HTTP 429)" in msg


def test_telegram_notifier_success():
    async def _test():
        notifier = TelegramNotifier(bot_token="test-bot-token", default_chat_id="12345678")
        mock_resp = MagicMock()
        mock_resp.status_code = 200

        with patch("httpx.AsyncClient.post", return_value=mock_resp):
            success = await notifier.send("JOB_COMPLETED", {"project_name": "Test Novel"})
            assert success is True

    asyncio.run(_test())


def test_telegram_notifier_missing_config():
    async def _test():
        # Without token
        notifier = TelegramNotifier(bot_token="", default_chat_id="12345678")
        assert await notifier.send("JOB_COMPLETED", {}) is False

        # Without chat_id
        notifier = TelegramNotifier(bot_token="test-token", default_chat_id="")
        assert await notifier.send("JOB_COMPLETED", {}) is False

    asyncio.run(_test())


def test_telegram_notifier_network_failure():
    async def _test():
        notifier = TelegramNotifier(bot_token="test-token", default_chat_id="12345678")
        with patch("httpx.AsyncClient.post", side_effect=Exception("Connection reset")):
            # Must NEVER raise exception, must return False safely
            success = await notifier.send("JOB_FAILED", {"project_name": "Test Novel"})
            assert success is False

    asyncio.run(_test())


def test_telegram_notifier_sync():
    notifier = TelegramNotifier(bot_token="test-token", default_chat_id="12345678")
    mock_resp = MagicMock()
    mock_resp.status_code = 200

    with patch("httpx.Client.post", return_value=mock_resp):
        assert notifier.send_sync("JOB_COMPLETED", {"project_name": "Test"}) is True


class DummyFailingProvider(NotificationProvider):
    name = "failing_dummy"

    async def send(self, event_type, payload):
        raise RuntimeError("Fatal crash inside provider")


def test_dispatcher_isolation_when_provider_crashes():
    async def _test():
        dispatcher = NotificationDispatcher(providers=[DummyFailingProvider()])
        results = await dispatcher.dispatch("JOB_COMPLETED", {})
        assert results == {"failing_dummy": False}

    asyncio.run(_test())


def test_notification_outbox_model_instantiation():
    outbox = NotificationOutbox(
        event_type="JOB_COMPLETED",
        aggregate_type="translation_job",
        aggregate_id=uuid.uuid4(),
        payload={"project_name": "My Story"},
        status="PENDING",
        attempt_count=0,
    )
    assert outbox.event_type == "JOB_COMPLETED"
    assert outbox.status == "PENDING"
    assert outbox.attempt_count == 0


def test_process_notification_outbox_worker_success():
    from app.workers.notification_worker import process_notification_outbox
    from app.core.database_sync import SyncSessionLocal

    outbox_id = uuid.uuid4()
    with SyncSessionLocal() as session:
        record = NotificationOutbox(
            id=outbox_id,
            event_type="JOB_COMPLETED",
            aggregate_type="translation_job",
            aggregate_id=uuid.uuid4(),
            payload={"project_name": "Integration Test Book"},
            status="PENDING",
            attempt_count=0,
        )
        session.add(record)
        session.commit()

    with patch("app.notifications.dispatcher.default_dispatcher.dispatch_sync", return_value={"telegram": True}):
        process_notification_outbox(str(outbox_id))

    with SyncSessionLocal() as session:
        updated = session.get(NotificationOutbox, outbox_id)
        assert updated is not None
        assert updated.status == "SENT"
        assert updated.processed_at is not None
        assert updated.attempt_count == 1

