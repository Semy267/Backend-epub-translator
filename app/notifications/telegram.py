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
        reply_markup: dict[str, Any] | None = None,
    ) -> bool:
        """Sends arbitrary formatted text message directly to a Telegram chat, optionally with reply_markup."""
        bot_token = self._bot_token
        if not bot_token:
            logger.warning("send_direct_message skipped: TELEGRAM_BOT_TOKEN is empty.")
            return False

        url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
        body: dict[str, Any] = {
            "chat_id": str(chat_id),
            "text": text,
            "parse_mode": parse_mode,
            "disable_web_page_preview": disable_web_page_preview,
        }
        if reply_markup:
            body["reply_markup"] = reply_markup

        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                response = await client.post(url, json=body)
                return response.status_code == 200
        except Exception as exc:
            logger.error("Failed to send direct Telegram message to %s: %s", chat_id, exc)
            return False

    async def edit_message_text(
        self,
        chat_id: str | int,
        message_id: int,
        text: str,
        parse_mode: str = "HTML",
        disable_web_page_preview: bool = True,
        reply_markup: dict[str, Any] | None = None,
    ) -> bool:
        """Edits an existing Telegram message in-place, updating its text and optional reply_markup."""
        bot_token = self._bot_token
        if not bot_token:
            logger.warning("edit_message_text skipped: TELEGRAM_BOT_TOKEN is empty.")
            return False

        url = f"https://api.telegram.org/bot{bot_token}/editMessageText"
        body: dict[str, Any] = {
            "chat_id": str(chat_id),
            "message_id": message_id,
            "text": text,
            "parse_mode": parse_mode,
            "disable_web_page_preview": disable_web_page_preview,
        }
        if reply_markup is not None:
            body["reply_markup"] = reply_markup

        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                response = await client.post(url, json=body)
                return response.status_code == 200
        except Exception as exc:
            logger.error("Failed to edit Telegram message %s in chat %s: %s", message_id, chat_id, exc)
            return False

    async def answer_callback_query(
        self,
        callback_query_id: str,
        text: str | None = None,
        show_alert: bool = False,
    ) -> bool:
        """Answers a callback_query to stop the Telegram client's loading spinner and optionally show toast/alert."""
        bot_token = self._bot_token
        if not bot_token:
            return False

        url = f"https://api.telegram.org/bot{bot_token}/answerCallbackQuery"
        body: dict[str, Any] = {"callback_query_id": callback_query_id}
        if text:
            body["text"] = text
        if show_alert:
            body["show_alert"] = True

        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.post(url, json=body)
                return response.status_code == 200
        except Exception as exc:
            logger.error("Failed to answer callback query %s: %s", callback_query_id, exc)
            return False

    async def set_bot_commands(
        self,
        commands: list[dict[str, str]] | None = None,
    ) -> bool:
        """Registers the bot's command list with Telegram via setMyCommands."""
        bot_token = self._bot_token
        if not bot_token:
            return False

        if commands is None:
            commands = [
                {"command": "projects", "description": "📚 Daftar buku & pilih proyek"},
                {"command": "progress", "description": "📊 Ringkasan progres seluruh proyek"},
                {"command": "help", "description": "ℹ️ Panduan & daftar perintah"},
            ]

        url = f"https://api.telegram.org/bot{bot_token}/setMyCommands"
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.post(url, json={"commands": commands})
                if response.status_code == 200:
                    logger.info("Successfully registered Telegram bot command menu.")
                    return True
                else:
                    logger.warning("Failed to register Telegram bot commands: %s", response.text)
                    return False
        except Exception as exc:
            logger.error("Error setting Telegram bot commands: %s", exc)
            return False


async def send_telegram_message(
    chat_id: str | int,
    text: str,
    bot_token: str | None = None,
    parse_mode: str = "HTML",
    reply_markup: dict[str, Any] | None = None,
) -> bool:
    """Convenience helper to send a Telegram message directly."""
    token = bot_token or settings.TELEGRAM_BOT_TOKEN
    if not token:
        return False
    notifier = TelegramNotifier(bot_token=token)
    return await notifier.send_direct_message(
        chat_id=chat_id, text=text, parse_mode=parse_mode, reply_markup=reply_markup
    )


async def edit_telegram_message(
    chat_id: str | int,
    message_id: int,
    text: str,
    bot_token: str | None = None,
    parse_mode: str = "HTML",
    reply_markup: dict[str, Any] | None = None,
) -> bool:
    """Convenience helper to edit an existing Telegram message in-place."""
    token = bot_token or settings.TELEGRAM_BOT_TOKEN
    if not token:
        return False
    notifier = TelegramNotifier(bot_token=token)
    return await notifier.edit_message_text(
        chat_id=chat_id,
        message_id=message_id,
        text=text,
        parse_mode=parse_mode,
        reply_markup=reply_markup,
    )


async def answer_telegram_callback(
    callback_query_id: str,
    text: str | None = None,
    show_alert: bool = False,
    bot_token: str | None = None,
) -> bool:
    """Convenience helper to acknowledge a callback query."""
    token = bot_token or settings.TELEGRAM_BOT_TOKEN
    if not token:
        return False
    notifier = TelegramNotifier(bot_token=token)
    return await notifier.answer_callback_query(
        callback_query_id=callback_query_id, text=text, show_alert=show_alert
    )


async def set_telegram_commands(
    commands: list[dict[str, str]] | None = None,
    bot_token: str | None = None,
) -> bool:
    """Convenience helper to register the bot's command menu with Telegram."""
    token = bot_token or settings.TELEGRAM_BOT_TOKEN
    if not token:
        return False
    notifier = TelegramNotifier(bot_token=token)
    return await notifier.set_bot_commands(commands=commands)

