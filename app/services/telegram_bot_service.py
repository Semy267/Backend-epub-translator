import asyncio
import html
import logging
import re
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

import httpx
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.models.chapter import Chapter
from app.models.project import Project
from app.models.translation_job import TranslationJob
from app.notifications.telegram import (
    send_telegram_message,
    edit_telegram_message,
    answer_telegram_callback,
    set_telegram_commands,
)
from app.notifications.templates import (
    render_all_projects_progress,
    render_help_message,
    render_projects_list_message,
    render_single_project_progress,
    slugify_title,
    render_projects_keyboard,
    render_project_detail_keyboard,
    render_all_progress_keyboard,
)
from app.services.job_service import JobService
from app.schemas.run import RetryFailedChaptersRequest

logger = logging.getLogger(__name__)


class TelegramBotService:
    """
    Interactive Telegram Bot service supporting multi-project queries:
    - /start or /help: Command directory & chat id
    - /projects: List all projects with clickable shortcuts
    - /progress or /status: Overview of all projects
    - /<project> progress: Detailed progress of specific project
    - /<project> retry: Trigger translation retry directly from Telegram
    """

    @classmethod
    def parse_command(cls, raw_text: str) -> tuple[str, str | None]:
        """
        Parses Telegram command variations into (action, query).
        Supported patterns:
        - '/start', '/help' -> ('help', None)
        - '/projects' -> ('projects', None)
        - '/progress', '/status' -> ('all_progress', None)
        - '/progress <name>', '/status <name>' -> ('project_progress', name)
        - '/<name> progress', '/<name> status' -> ('project_progress', name)
        - '/<name>_progress', '/<name>_status' -> ('project_progress', name)
        - '/retry <name>', '/<name> retry', '/<name>_retry' -> ('retry', name)
        """
        text = raw_text.strip()
        if not text.startswith("/"):
            return ("unknown", text)

        # Strip bot username if mentioned (e.g. /projects@MyBot -> /projects)
        parts = text.split(maxsplit=1)
        cmd_part = parts[0].split("@")[0]  # e.g. /harry_potter_progress or /progress
        arg_part = parts[1].strip() if len(parts) > 1 else ""

        # Remove leading slash
        cmd_clean = cmd_part[1:].strip()

        # Direct static commands
        if cmd_clean in ("start", "help"):
            return ("help", None)
        if cmd_clean == "projects":
            return ("projects", None)
        if cmd_clean in ("progress", "status"):
            if arg_part:
                return ("project_progress", arg_part)
            return ("all_progress", None)
        if cmd_clean == "retry":
            if arg_part:
                return ("retry", arg_part)
            return ("retry_missing_arg", None)

        # Suffix matching: e.g. /harry_potter_progress or /p1_progress
        if cmd_clean.endswith("_progress") or cmd_clean.endswith("_status"):
            proj_name = re.sub(r"_(progress|status)$", "", cmd_clean)
            return ("project_progress", proj_name)
        if cmd_clean.endswith("_retry"):
            proj_name = re.sub(r"_retry$", "", cmd_clean)
            return ("retry", proj_name)

        # Space separated: /harry_potter progress or /harry_potter retry
        if arg_part.lower() in ("progress", "status"):
            return ("project_progress", cmd_clean)
        if arg_part.lower() == "retry":
            return ("retry", cmd_clean)

        # Fallback: treat /<name> as project progress request
        return ("project_progress", cmd_clean)

    @classmethod
    async def resolve_project(cls, session: AsyncSession, query: str) -> Project | None:
        """
        Resolves a user query to a Project entity using:
        1. Ordinal index: 'p1', 'p2', '1', '2'
        2. Exact UUID or UUID prefix
        3. Slug title: slugify(project.name)
        4. Case-insensitive substring in title
        """
        q = query.strip().lower()
        if not q:
            return None

        # Fetch all projects ordered by creation time
        projects = list(
            (await session.execute(select(Project).order_by(Project.created_at.asc()))).scalars().all()
        )
        if not projects:
            return None

        # 1. Check index pattern: p1, p2, 1, 2
        idx_match = re.match(r"^p?(\d+)$", q)
        if idx_match:
            idx = int(idx_match.group(1))
            if 1 <= idx <= len(projects):
                return projects[idx - 1]

        # 2. Check UUID prefix
        for p in projects:
            if str(p.id).lower().startswith(q):
                return p

        # 3. Check slugified title exact match
        for p in projects:
            if slugify_title(p.name) == q:
                return p

        # 4. Check case-insensitive substring
        for p in projects:
            if q in p.name.lower() or q in slugify_title(p.name):
                return p

        return None

    @classmethod
    async def get_projects_data(cls, session: AsyncSession) -> list[dict[str, Any]]:
        """Gathers list of all projects with their latest job & chapter info."""
        projects = list(
            (await session.execute(select(Project).order_by(Project.created_at.asc()))).scalars().all()
        )
        results = []
        for p in projects:
            # Latest job
            latest_job = (
                await session.execute(
                    select(TranslationJob)
                    .where(TranslationJob.project_id == p.id)
                    .order_by(TranslationJob.created_at.desc())
                    .limit(1)
                )
            ).scalar_one_or_none()

            # Chapter counts
            total_chapters = (
                await session.execute(
                    select(func.count(Chapter.id)).where(Chapter.project_id == p.id)
                )
            ).scalar_one() or 0

            completed_chapters = (
                await session.execute(
                    select(func.count(Chapter.id)).where(
                        Chapter.project_id == p.id, Chapter.status == "COMPLETED"
                    )
                )
            ).scalar_one() or 0

            failed_chapters_count = (
                await session.execute(
                    select(func.count(Chapter.id)).where(
                        Chapter.project_id == p.id, Chapter.status.in_(["FAILED", "REFUSED"])
                    )
                )
            ).scalar_one() or 0

            # Active translating chapter or first pending
            current_ch = (
                await session.execute(
                    select(Chapter)
                    .where(Chapter.project_id == p.id, Chapter.status == "TRANSLATING")
                    .order_by(Chapter.order.asc())
                    .limit(1)
                )
            ).scalar_one_or_none()

            if not current_ch and p.status in ["TRANSLATING", "QUEUED"]:
                current_ch = (
                    await session.execute(
                        select(Chapter)
                        .where(Chapter.project_id == p.id, Chapter.status != "COMPLETED")
                        .order_by(Chapter.order.asc())
                        .limit(1)
                    )
                ).scalar_one_or_none()

            duration = None
            if latest_job and latest_job.started_at:
                end_time = latest_job.completed_at or datetime.now(timezone.utc)
                duration = (end_time - latest_job.started_at).total_seconds()

            results.append(
                {
                    "id": str(p.id),
                    "title": p.name,
                    "status": p.status,
                    "source_language": p.source_language,
                    "target_language": p.target_language,
                    "progress": latest_job.progress if latest_job else (1.0 if p.status == "COMPLETED" else 0.0),
                    "current_stage": latest_job.current_stage if latest_job else p.status,
                    "current_chapter": current_ch.title or current_ch.source_identifier if current_ch else ("Selesai" if p.status == "COMPLETED" else "Belum dimulai"),
                    "current_chapter_order": current_ch.order if current_ch else None,
                    "total_chapters": total_chapters,
                    "completed_chapters": completed_chapters,
                    "failed_chapters_count": failed_chapters_count,
                    "input_tokens": latest_job.input_tokens if latest_job else 0,
                    "output_tokens": latest_job.output_tokens if latest_job else 0,
                    "duration_seconds": duration,
                }
            )
        return results

    @classmethod
    async def handle_callback_query(cls, cb: dict[str, Any], bot_token: str | None = None) -> bool:
        """
        Handles interactive button presses (callback_query) in Telegram.
        Dynamically morphs the message into project detail or project list.
        """
        callback_id = cb.get("id")
        data = cb.get("data", "").strip()
        message = cb.get("message") or {}
        chat = message.get("chat") or {}
        chat_id = chat.get("id")
        message_id = message.get("message_id")

        if not callback_id or not chat_id or not message_id:
            return False

        token = bot_token or settings.TELEGRAM_BOT_TOKEN

        # Always acknowledge callback to dismiss Telegram client loading spinner
        await answer_telegram_callback(callback_query_id=callback_id, bot_token=token)

        async with AsyncSessionLocal() as session:
            # 1. Detail project view: proj:<uuid>
            if data.startswith("proj:"):
                proj_id = data.split(":", 1)[1].strip()
                projects_data = await cls.get_projects_data(session)
                p_data = next((p for p in projects_data if p["id"] == proj_id), None)
                if not p_data:
                    project = await cls.resolve_project(session, proj_id)
                    if project:
                        p_data = next((p for p in projects_data if p["id"] == str(project.id)), None)

                if p_data:
                    text = render_single_project_progress(p_data)
                    markup = render_project_detail_keyboard(p_data)
                else:
                    text = "❌ Proyek tidak ditemukan atau telah dihapus."
                    markup = render_all_progress_keyboard()

                return await edit_telegram_message(
                    chat_id=chat_id,
                    message_id=message_id,
                    text=text,
                    reply_markup=markup,
                    bot_token=token,
                )

            # 2. Return to project list: cmd:projects
            elif data == "cmd:projects":
                projects_data = await cls.get_projects_data(session)
                text = render_projects_list_message(projects_data)
                markup = render_projects_keyboard(projects_data)
                return await edit_telegram_message(
                    chat_id=chat_id,
                    message_id=message_id,
                    text=text,
                    reply_markup=markup,
                    bot_token=token,
                )

            # 3. View all projects progress: cmd:all_progress
            elif data == "cmd:all_progress":
                projects_data = await cls.get_projects_data(session)
                text = render_all_projects_progress(projects_data)
                markup = render_all_progress_keyboard()
                return await edit_telegram_message(
                    chat_id=chat_id,
                    message_id=message_id,
                    text=text,
                    reply_markup=markup,
                    bot_token=token,
                )

            # 4. Trigger Retry via button: retry:<uuid>
            elif data.startswith("retry:"):
                proj_id = data.split(":", 1)[1].strip()
                project = await cls.resolve_project(session, proj_id)
                if not project:
                    await answer_telegram_callback(
                        callback_query_id=callback_id,
                        text="❌ Proyek tidak ditemukan.",
                        show_alert=True,
                        bot_token=token,
                    )
                    return False

                if project.status in ["TRANSLATING", "QUEUED"]:
                    await answer_telegram_callback(
                        callback_query_id=callback_id,
                        text="⚠️ Proyek sedang berjalan aktif.",
                        show_alert=True,
                        bot_token=token,
                    )
                else:
                    job_service = JobService(session)
                    try:
                        failed_count = (
                            await session.execute(
                                select(func.count(Chapter.id)).where(
                                    Chapter.project_id == project.id,
                                    Chapter.status.in_(["FAILED", "REFUSED"]),
                                )
                            )
                        ).scalar_one() or 0

                        if failed_count > 0:
                            await job_service.enqueue_retry_failed(
                                project_id=project.id,
                                request=RetryFailedChaptersRequest(chapter_ids=None),
                            )
                        else:
                            await job_service.start_job(project_id=project.id)

                        await answer_telegram_callback(
                            callback_query_id=callback_id,
                            text="🚀 Translasi dimulai di background!",
                            show_alert=False,
                            bot_token=token,
                        )
                    except Exception as e:
                        logger.error("Error retrying project via button: %s", e)
                        await answer_telegram_callback(
                            callback_query_id=callback_id,
                            text=f"❌ Gagal: {str(e)[:50]}",
                            show_alert=True,
                            bot_token=token,
                        )

                # Re-fetch & edit message with updated project status
                projects_data = await cls.get_projects_data(session)
                p_data = next((p for p in projects_data if p["id"] == str(project.id)), None)
                if p_data:
                    text = render_single_project_progress(p_data)
                    markup = render_project_detail_keyboard(p_data)
                    return await edit_telegram_message(
                        chat_id=chat_id,
                        message_id=message_id,
                        text=text,
                        reply_markup=markup,
                        bot_token=token,
                    )
                return True

        return False

    @classmethod
    async def handle_update(cls, update: dict[str, Any], bot_token: str | None = None) -> bool:
        """Processes a single update object received from webhook or getUpdates."""
        # 1. Handle interactive button clicks (callback_query)
        callback_query = update.get("callback_query")
        if callback_query:
            return await cls.handle_callback_query(callback_query, bot_token=bot_token)

        # 2. Handle text messages
        message = update.get("message") or update.get("edited_message")
        if not message:
            return False

        chat = message.get("chat")
        if not chat or "id" not in chat:
            return False

        chat_id = chat["id"]
        text = message.get("text", "").strip()
        if not text:
            return False

        action, query = cls.parse_command(text)
        token = bot_token or settings.TELEGRAM_BOT_TOKEN

        async with AsyncSessionLocal() as session:
            if action == "help":
                reply = render_help_message(chat_id=chat_id)
                help_markup = {
                    "inline_keyboard": [
                        [
                            {"text": "📚 Buka Daftar Proyek", "callback_data": "cmd:projects"},
                            {"text": "📊 Status Progres", "callback_data": "cmd:all_progress"},
                        ]
                    ]
                }
                return await send_telegram_message(
                    chat_id=chat_id, text=reply, bot_token=token, reply_markup=help_markup
                )

            elif action == "projects":
                projects_data = await cls.get_projects_data(session)
                reply = render_projects_list_message(projects_data)
                markup = render_projects_keyboard(projects_data)
                return await send_telegram_message(
                    chat_id=chat_id, text=reply, bot_token=token, reply_markup=markup
                )

            elif action == "all_progress":
                projects_data = await cls.get_projects_data(session)
                reply = render_all_projects_progress(projects_data)
                markup = render_all_progress_keyboard()
                return await send_telegram_message(
                    chat_id=chat_id, text=reply, bot_token=token, reply_markup=markup
                )

            elif action == "project_progress":
                if not query:
                    reply = "⚠️ Mohon sebutkan nama atau nomor proyek. Contoh: <code>/p1 progress</code> atau <code>/projects</code>"
                    return await send_telegram_message(chat_id=chat_id, text=reply, bot_token=token)
                else:
                    project = await cls.resolve_project(session, query)
                    if not project:
                        reply = (
                            f"❌ Proyek dengan nama/kode <code>{html.escape(query)}</code> tidak ditemukan.\n\n"
                            "💡 Ketik <code>/projects</code> untuk melihat daftar nama dan shortcut buku yang tersedia."
                        )
                        return await send_telegram_message(chat_id=chat_id, text=reply, bot_token=token)
                    else:
                        projects_data = await cls.get_projects_data(session)
                        p_data = next((p for p in projects_data if p["id"] == str(project.id)), None)
                        if p_data:
                            reply = render_single_project_progress(p_data)
                            markup = render_project_detail_keyboard(p_data)
                            return await send_telegram_message(
                                chat_id=chat_id, text=reply, bot_token=token, reply_markup=markup
                            )
                        else:
                            reply = f"📖 <b>{html.escape(project.name)}</b>\nStatus: <code>{project.status}</code>"
                            return await send_telegram_message(chat_id=chat_id, text=reply, bot_token=token)

            elif action == "retry":
                if not query:
                    reply = "⚠️ Mohon sebutkan buku yang ingin di-retry. Contoh: <code>/p1 retry</code> atau <code>/harry_potter retry</code>"
                else:
                    project = await cls.resolve_project(session, query)
                    if not project:
                        reply = (
                            f"❌ Proyek dengan nama/kode <code>{html.escape(query)}</code> tidak ditemukan.\n\n"
                            "💡 Ketik <code>/projects</code> untuk melihat daftar buku yang tersedia."
                        )
                    elif project.status in ["TRANSLATING", "QUEUED"]:
                        slug = slugify_title(project.name)
                        reply = (
                            f"⚠️ <b>{html.escape(project.name)}</b> saat ini sedang dalam proses translasi aktif.\n\n"
                            f"Anda tidak perlu me-retry. Ketik <code>/{slug}_progress</code> untuk memantau progresnya."
                        )
                    else:
                        job_service = JobService(session)
                        try:
                            # Check if there are failed chapters to retry selectively
                            failed_count = (
                                await session.execute(
                                    select(func.count(Chapter.id)).where(
                                        Chapter.project_id == project.id, Chapter.status.in_(["FAILED", "REFUSED"])
                                    )
                                )
                            ).scalar_one() or 0

                            if failed_count > 0:
                                await job_service.enqueue_retry_failed(
                                    project_id=project.id,
                                    request=RetryFailedChaptersRequest(chapter_ids=None),
                                )
                                retry_type_desc = f"{failed_count} chapter yang gagal/refused"
                            else:
                                await job_service.start_job(project_id=project.id)
                                retry_type_desc = "seluruh chapter yang belum selesai"

                            slug = slugify_title(project.name)
                            reply = (
                                f"🚀 <b>[AI EPUB Translator] Translasi Ulang Dimulai!</b>\n\n"
                                f"📖 <b>Buku:</b> {html.escape(project.name)}\n"
                                f"🔄 <b>Tindakan:</b> Memproses {retry_type_desc} di background.\n\n"
                                f"👉 Pantau progres: <code>/{slug}_progress</code>"
                            )
                        except Exception as e:
                            logger.error("Failed to retry project %s via Telegram: %s", project.id, e)
                            reply = (
                                f"❌ Gagal memulai retry untuk <b>{html.escape(project.name)}</b>:\n"
                                f"<code>{html.escape(str(e))}</code>\n\n"
                                "💡 Silakan cek status buku di web dashboard."
                            )

            elif action == "retry_missing_arg":
                reply = "⚠️ Mohon sebutkan nama atau nomor proyek yang ingin di-retry. Contoh: <code>/p1 retry</code> atau ketik <code>/projects</code>"

            else:
                reply = (
                    "❓ <i>Perintah tidak dikenali.</i>\n\n"
                    "Ketik <b>/help</b> atau <b>/projects</b> untuk melihat panduan perintah yang tersedia."
                )

        return await send_telegram_message(chat_id=chat_id, text=reply, bot_token=token)

    @classmethod
    async def start_polling(cls, bot_token: str) -> None:
        """
        Long-polling worker that listens for incoming Telegram messages
        without requiring an exposed public webhook URL.
        """
        if not bot_token:
            logger.info("Telegram long polling stopped: No bot token configured.")
            return

        logger.info("Starting Telegram Bot long-polling worker...")

        # 1. Register command menu with Telegram API on startup
        try:
            await set_telegram_commands(bot_token=bot_token)
        except Exception as cmd_err:
            logger.warning("Failed to register Telegram bot commands: %s", cmd_err)

        offset = 0
        url = f"https://api.telegram.org/bot{bot_token}/getUpdates"

        async with httpx.AsyncClient(timeout=35.0) as client:
            while True:
                try:
                    params = {"offset": offset, "timeout": 25}
                    response = await client.get(url, params=params)

                    if response.status_code == 200:
                        data = response.json()
                        updates = data.get("result", [])
                        for update in updates:
                            update_id = update["update_id"]
                            offset = max(offset, update_id + 1)
                            try:
                                await cls.handle_update(update, bot_token=bot_token)
                            except Exception as u_err:
                                logger.error("Error processing Telegram update %s: %s", update_id, u_err)
                    elif response.status_code == 409:
                        # Webhook is active elsewhere, yield to webhook
                        logger.warning("Telegram getUpdates 409 Conflict: A webhook is active. Polling paused for 60s.")
                        await asyncio.sleep(60.0)
                    else:
                        logger.warning("Telegram getUpdates returned status %d: %s", response.status_code, response.text)
                        await asyncio.sleep(5.0)

                except asyncio.CancelledError:
                    logger.info("Telegram Bot polling worker cancelled.")
                    break
                except httpx.HTTPError as net_err:
                    logger.debug("Telegram polling network timeout/error: %s (retrying...)", net_err)
                    await asyncio.sleep(2.0)
                except Exception as exc:
                    logger.error("Unexpected error in Telegram polling loop: %s", exc)
                    await asyncio.sleep(5.0)
