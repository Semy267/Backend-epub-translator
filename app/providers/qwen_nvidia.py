from pathlib import Path
from app.core.config import settings
from app.providers.base import TranslationProvider, LLM


class QwenNvidiaProvider(TranslationProvider):
    def create_llm(self, cache_path: Path | None = None) -> LLM:
        if not settings.NVIDIA_API_KEY:
            raise ValueError("NVIDIA_API_KEY environment variable is not configured.")

        return LLM(
            key=settings.NVIDIA_API_KEY,
            url=settings.NVIDIA_BASE_URL,
            model=settings.NVIDIA_MODEL,
            token_encoding="cl100k_base",
            temperature=settings.TRANSLATION_TEMPERATURE,
            cache_path=cache_path,
            retry_times=settings.TRANSLATION_MAX_RETRIES,
            retry_interval_seconds=15.0,
            min_request_interval_seconds=4.5,
            timeout=300.0,  # 5 min per request; prevents hung API calls blocking the worker forever
        )
