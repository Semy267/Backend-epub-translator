from pathlib import Path
from app.core.config import settings
from app.providers.base import TranslationProvider, LLM


class GeminiProvider(TranslationProvider):
    def create_llm(self, cache_path: Path | None = None) -> LLM:
        if not settings.GEMINI_API_KEY:
            raise ValueError("GEMINI_API_KEY environment variable is not configured.")

        return LLM(
            key=settings.GEMINI_API_KEY,
            url="https://generativelanguage.googleapis.com/v1beta/openai/",
            model=settings.GEMINI_MODEL,
            token_encoding="cl100k_base",
            cache_path=cache_path,
            retry_times=settings.TRANSLATION_MAX_RETRIES,
            retry_interval_seconds=15.0,
        )
