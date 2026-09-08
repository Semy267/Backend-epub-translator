import logging
from typing import Any
import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_async_db
from app.services.telegram_bot_service import TelegramBotService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/telegram", tags=["telegram"])


class WebhookSetRequest(BaseModel):
    webhook_url: str | None = None
    secret_token: str | None = None


@router.post("/webhook", status_code=status.HTTP_200_OK)
async def telegram_webhook(request: Request):
    """
    Receives incoming updates from Telegram Bot Webhook.
    Handles /progress, /status, /projects, /<project> progress, and /<project> retry.
    """
    try:
        update_data = await request.json()
    except Exception as exc:
        logger.warning("Invalid JSON received on Telegram webhook: %s", exc)
        return {"status": "ignored"}

    try:
        await TelegramBotService.handle_update(update_data)
    except Exception as exc:
        logger.error("Failed to process Telegram webhook update: %s", exc)

    return {"status": "ok"}


@router.get("/progress")
async def get_progress_preview(db: AsyncSession = Depends(get_async_db)):
    """
    HTTP preview of project progress matching Telegram /progress command output.
    """
    projects_data = await TelegramBotService.get_projects_data(db)
    from app.notifications.templates import render_all_projects_progress
    formatted_message = render_all_projects_progress(projects_data)
    return {
        "projects_count": len(projects_data),
        "projects": projects_data,
        "telegram_message_html": formatted_message,
    }


@router.get("/projects")
async def get_projects_preview(db: AsyncSession = Depends(get_async_db)):
    """
    HTTP preview of projects list matching Telegram /projects command output.
    """
    projects_data = await TelegramBotService.get_projects_data(db)
    from app.notifications.templates import render_projects_list_message
    formatted_message = render_projects_list_message(projects_data)
    return {
        "projects_count": len(projects_data),
        "projects": projects_data,
        "telegram_message_html": formatted_message,
    }


@router.post("/set-webhook")
async def set_telegram_webhook(data: WebhookSetRequest):
    """
    Registers this server's webhook URL with Telegram Bot API.
    """
    token = settings.TELEGRAM_BOT_TOKEN
    if not token:
        raise HTTPException(status_code=400, detail="TELEGRAM_BOT_TOKEN is not configured in settings")

    target_url = data.webhook_url or (
        f"{settings.BACKEND_PUBLIC_URL.rstrip('/')}/api/telegram/webhook"
        if settings.BACKEND_PUBLIC_URL
        else None
    )
    if not target_url:
        raise HTTPException(
            status_code=400,
            detail="Must provide webhook_url or configure BACKEND_PUBLIC_URL in environment variables",
        )

    telegram_api_url = f"https://api.telegram.org/bot{token}/setWebhook"
    payload = {"url": target_url}
    if data.secret_token:
        payload["secret_token"] = data.secret_token

    async with httpx.AsyncClient(timeout=15.0) as client:
        res = await client.post(telegram_api_url, json=payload)
        return res.json()


@router.post("/delete-webhook")
async def delete_telegram_webhook():
    """
    Deletes the webhook on Telegram so long-polling (getUpdates) can operate without conflict.
    """
    token = settings.TELEGRAM_BOT_TOKEN
    if not token:
        raise HTTPException(status_code=400, detail="TELEGRAM_BOT_TOKEN is not configured in settings")

    telegram_api_url = f"https://api.telegram.org/bot{token}/deleteWebhook"
    async with httpx.AsyncClient(timeout=15.0) as client:
        res = await client.post(telegram_api_url, json={"drop_pending_updates": False})
        return res.json()


@router.get("/webhook-info")
async def get_telegram_webhook_info():
    """
    Queries current webhook configuration from Telegram Bot API.
    """
    token = settings.TELEGRAM_BOT_TOKEN
    if not token:
        raise HTTPException(status_code=400, detail="TELEGRAM_BOT_TOKEN is not configured in settings")

    telegram_api_url = f"https://api.telegram.org/bot{token}/getWebhookInfo"
    async with httpx.AsyncClient(timeout=15.0) as client:
        res = await client.get(telegram_api_url)
        return res.json()
