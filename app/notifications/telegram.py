import logging
from typing import Any
import httpx
from app.core.config import settings
from app.notifications.base import NotificationProvider
from app.notifications.templates import render_telegram_message

logger = logging.getLogger(__name__)


class TelegramNotifier(NotificationProvider):
    name: str = "telegram"

    def __init__(self, bot_token: str | None = None, default_chat_id: str | None = None):
        self._bot_token = bot_token or settings.TELEGRAM_BOT_TOKEN
        self._default_chat_id = default_chat_id or settings.TELEGRAM_CHAT_ID

    async def send(self, event_type: str, payload: dict[str, Any]) -> bool:
        if not settings.TELEGRAM_NOTIFICATIONS_ENABLED:
            logger.info("Telegram notifications are disabled in settings.")
            return True

        bot_token = self._bot_token
        if not bot_token:
            logger.warning("Telegram notification skipped: TELEGRAM_BOT_TOKEN is not configured.")
            return False

        # Support user/project specific chat_id or fall back to system default
        chat_id = payload.get("telegram_chat_id") or self._default_chat_id
        if not chat_id:
            logger.warning("Telegram notification skipped: No chat_id provided.")
            return False

        message_text = render_telegram_message(event_type, payload)
        url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
        body = {
            "chat_id": chat_id,
            "text": message_text,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        }

        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                response = await client.post(url, json=body)
                if response.status_code == 200:
                    logger.info("Telegram notification successfully sent for event %s to chat %s", event_type, chat_id)
                    return True
                else:
                    logger.error(
                        "Telegram API responded with status %d: %s",
                        response.status_code,
                        response.text,
                    )
                    return False
        except httpx.HTTPError as exc:
            logger.error("Failed to deliver Telegram notification due to network error: %s", exc)
            return False
        except Exception as exc:
            logger.error("Unexpected error delivering Telegram notification: %s", exc)
            return False

    def send_sync(self, event_type: str, payload: dict[str, Any]) -> bool:
        """Synchronous variant for execution in Celery worker thread."""
        if not settings.TELEGRAM_NOTIFICATIONS_ENABLED:
            return True

        bot_token = self._bot_token
        if not bot_token:
            return False

        chat_id = payload.get("telegram_chat_id") or self._default_chat_id
        if not chat_id:
            return False

        message_text = render_telegram_message(event_type, payload)
        url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
        body = {
            "chat_id": chat_id,
            "text": message_text,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        }

        try:
            with httpx.Client(timeout=15.0) as client:
                response = client.post(url, json=body)
                return response.status_code == 200
        except Exception as exc:
            logger.error("Synchronous Telegram delivery failed: %s", exc)
            return False

    async def send_direct_message(
        self,
        chat_id: str | int,
        text: str,
        parse_mode: str = "HTML",
        disable_web_page_preview: bool = True,
    ) -> bool:
        """Sends arbitrary formatted text message directly to a Telegram chat."""
        bot_token = self._bot_token
        if not bot_token:
            logger.warning("send_direct_message skipped: TELEGRAM_BOT_TOKEN is empty.")
            return False

        url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
        body = {
            "chat_id": str(chat_id),
            "text": text,
            "parse_mode": parse_mode,
            "disable_web_page_preview": disable_web_page_preview,
        }

        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                response = await client.post(url, json=body)
                return response.status_code == 200
        except Exception as exc:
            logger.error("Failed to send direct Telegram message to %s: %s", chat_id, exc)
            return False


async def send_telegram_message(
    chat_id: str | int,
    text: str,
    bot_token: str | None = None,
    parse_mode: str = "HTML",
) -> bool:
    """Convenience helper to send a Telegram message directly."""
    token = bot_token or settings.TELEGRAM_BOT_TOKEN
    if not token:
        return False
    notifier = TelegramNotifier(bot_token=token)
    return await notifier.send_direct_message(chat_id=chat_id, text=text, parse_mode=parse_mode)

