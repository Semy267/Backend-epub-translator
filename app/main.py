import asyncio
import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from slowapi.errors import RateLimitExceeded
from app.core.config import settings
from app.core.rate_limiter import limiter, rate_limit_exceeded_handler
from app.middleware.security_headers import SecurityHeadersMiddleware
from app.core.socketio_app import socket_app
from app.api.projects import router as projects_router
from app.api.jobs import router as jobs_router
from app.api.glossary import router as glossary_router
from app.api.analytics import router as analytics_router
from app.api.extractions import router as extractions_router
from app.api.revisions import router as revisions_router
from app.api.reader import router as reader_router
from app.api.image_tr import router as image_tr_router
from app.api.tm import router as tm_router
from app.api.auth import router as auth_router
from app.api.telegram import router as telegram_router
from app.services.telegram_bot_service import TelegramBotService

logger = logging.getLogger(__name__)


from app.core.database import AsyncSessionLocal
from app.core.security_auth import get_password_hash
from app.models.user import User
from app.repositories.user_repository import UserRepository
from app.services.project_cleanup_service import ProjectCleanupService


async def seed_superadmin():
    """Ensures a default Superadmin account exists on startup and adopts orphan projects."""
    if not settings.SUPERADMIN_EMAIL or not settings.SUPERADMIN_PASSWORD:
        return
    async with AsyncSessionLocal() as session:
        repo = UserRepository(session)
        admin = await repo.get_by_email(settings.SUPERADMIN_EMAIL)
        if not admin:
            logger.info("Seeding default Superadmin user: %s", settings.SUPERADMIN_EMAIL)
            admin = User(
                email=settings.SUPERADMIN_EMAIL,
                hashed_password=get_password_hash(settings.SUPERADMIN_PASSWORD),
                full_name="Superadmin",
                role="SUPERADMIN",
                is_active=True,
                is_anonymous=False,
            )
            session.add(admin)
            await session.commit()
            await session.refresh(admin)

        # Reassign any legacy orphan projects (user_id is None) to Superadmin
        from sqlalchemy import update
        from app.models.project import Project
        stmt = (
            update(Project)
            .where(Project.user_id.is_(None))
            .values(user_id=admin.id, is_guest=False, expires_at=None)
        )
        result = await session.execute(stmt)
        if result.rowcount > 0:
            logger.info("Reassigned %d legacy orphan project(s) to superadmin (%s)", result.rowcount, admin.email)
            await session.commit()


async def periodic_guest_cleanup():
    """Periodically cleans up expired guest demo projects every hour."""
    while True:
        try:
            async with AsyncSessionLocal() as session:
                await ProjectCleanupService.cleanup_expired_async(session)
        except Exception as exc:
            logger.warning("Error during periodic guest project cleanup: %s", exc)
        await asyncio.sleep(3600)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # 1. Seed Superadmin account
    try:
        await seed_superadmin()
    except Exception as exc:
        logger.warning("Failed to seed superadmin: %s", exc)

    # 2. Cleanup expired guest projects on startup
    try:
        async with AsyncSessionLocal() as session:
            await ProjectCleanupService.cleanup_expired_async(session)
    except Exception as exc:
        logger.warning("Initial guest cleanup skipped: %s", exc)

    # 2b. Unstick any legacy jobs left in CANCEL_REQUESTED across restarts
    try:
        from datetime import datetime, timezone
        from sqlalchemy import select, update
        from app.models.translation_job import TranslationJob
        from app.models.translation_run import TranslationRun
        from app.models.project import Project

        async with AsyncSessionLocal() as session:
            stuck_rows = (
                await session.execute(
                    select(TranslationJob.id, TranslationJob.project_id, TranslationJob.run_id)
                    .where(TranslationJob.status == "CANCEL_REQUESTED")
                )
            ).all()
            if stuck_rows:
                now_utc = datetime.now(timezone.utc)
                job_ids = [r[0] for r in stuck_rows]
                proj_ids = list({r[1] for r in stuck_rows})
                run_ids = [r[2] for r in stuck_rows if r[2] is not None]
                await session.execute(
                    update(TranslationJob)
                    .where(TranslationJob.id.in_(job_ids))
                    .values(status="CANCELLED", completed_at=now_utc, updated_at=now_utc)
                )
                await session.execute(
                    update(Project)
                    .where(Project.id.in_(proj_ids), Project.status.in_(["QUEUED", "TRANSLATING"]))
                    .values(status="READY", updated_at=now_utc)
                )
                if run_ids:
                    await session.execute(
                        update(TranslationRun)
                        .where(TranslationRun.id.in_(run_ids))
                        .values(status="CANCELLED", completed_at=now_utc)
                    )
                await session.commit()
                logger.info("Resolved %d stuck CANCEL_REQUESTED job(s) on startup.", len(job_ids))
    except Exception as exc:
        logger.warning("Stuck job cleanup skipped: %s", exc)

    # 3. Background tasks
    cleanup_task = asyncio.create_task(periodic_guest_cleanup())

    polling_task = None
    if settings.TELEGRAM_BOT_TOKEN and settings.TELEGRAM_BOT_POLLING:
        logger.info("Initializing Telegram Bot background polling...")
        polling_task = asyncio.create_task(
            TelegramBotService.start_polling(settings.TELEGRAM_BOT_TOKEN)
        )
    try:
        yield
    finally:
        cleanup_task.cancel()
        if polling_task:
            polling_task.cancel()
            try:
                await polling_task
            except asyncio.CancelledError:
                pass


app = FastAPI(
    title="AI EPUB Translator API",
    version="0.1.0",
    lifespan=lifespan,
)

# 1. SlowAPI Rate Limiter state & error handler
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, rate_limit_exceeded_handler)

# 2. Defensive HTTP Security Headers Middleware
app.add_middleware(SecurityHeadersMiddleware)

# 3. Strict Whitelisted CORS Middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.get_allowed_origins(),
    allow_origin_regex=settings.ALLOWED_ORIGIN_REGEX or None,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)

app.include_router(projects_router)
app.include_router(jobs_router)
app.include_router(glossary_router)
app.include_router(analytics_router)
app.include_router(extractions_router)
app.include_router(revisions_router)
app.include_router(reader_router)
app.include_router(image_tr_router)
app.include_router(tm_router)
app.include_router(auth_router)



@app.get("/health")
async def health_check():
    return {"status": "ok", "app": "AI EPUB Translator API"}


app.mount("/socket.io", socket_app)
