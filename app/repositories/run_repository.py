import uuid
from datetime import datetime, timezone
from sqlalchemy import select, desc
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.translation_run import TranslationRun


class RunRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def create(
        self,
        project_id: uuid.UUID,
        type: str,
        job_id: uuid.UUID | None = None,
        model: str | None = None,
        provider: str | None = None,
        ignore_tm: bool = False,
        use_glossary: bool = True,
        use_previous_as_input: bool = False,
        custom_instructions: str | None = None,
        selected_chapter_ids: list[str] | None = None,
    ) -> TranslationRun:
        run = TranslationRun(
            project_id=project_id,
            job_id=job_id,
            type=type,
            status="QUEUED",
            model=model,
            provider=provider,
            ignore_tm=ignore_tm,
            use_glossary=use_glossary,
            use_previous_as_input=use_previous_as_input,
            custom_instructions=custom_instructions,
            selected_chapter_ids=selected_chapter_ids,
        )
        self.session.add(run)
        await self.session.flush()
        return run

    async def get_by_id(self, run_id: uuid.UUID) -> TranslationRun | None:
        result = await self.session.execute(
            select(TranslationRun).where(TranslationRun.id == run_id)
        )
        return result.scalar_one_or_none()

    async def list_by_project(self, project_id: uuid.UUID) -> list[TranslationRun]:
        result = await self.session.execute(
            select(TranslationRun)
            .where(TranslationRun.project_id == project_id)
            .order_by(desc(TranslationRun.created_at))
        )
        return list(result.scalars().all())

    async def update_status(
        self, run: TranslationRun, status: str, completed_at: datetime | None = None
    ) -> TranslationRun:
        run.status = status
        if completed_at is not None:
            run.completed_at = completed_at
        elif status in ["COMPLETED", "FAILED", "CANCELLED"] and run.completed_at is None:
            run.completed_at = datetime.now(timezone.utc)
        await self.session.flush()
        return run

    async def update_tokens(
        self, run: TranslationRun, input_tokens: int, output_tokens: int, cached_tokens: int
    ) -> TranslationRun:
        run.input_tokens = input_tokens
        run.output_tokens = output_tokens
        run.cached_tokens = cached_tokens
        await self.session.flush()
        return run
