from pathlib import Path
from app.core.config import settings
from app.providers.base import TranslationProvider, LLM


class OpenAIProvider(TranslationProvider):
    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        base_url: str | None = None,
    ):
        self._api_key = api_key or settings.OPENAI_API_KEY
        self._model = model or settings.OPENAI_MODEL or "gpt-4o-mini"
        self._base_url = base_url or settings.OPENAI_BASE_URL or "https://api.openai.com/v1"

    @property
    def api_key(self) -> str | None:
        return self._api_key

    @property
    def model(self) -> str:
        return self._model

    @property
    def base_url(self) -> str:
        return self._base_url

    def create_llm(self, cache_path: Path | None = None) -> LLM:
        if not self._api_key:
            raise ValueError(
                "OpenAI API Key is not configured. Please supply an API key in project settings or environment."
            )

        # Select proper token encoding for modern OpenAI models (o200k_base or cl100k_base)
        token_encoding = "o200k_base" if "gpt-4o" in self._model or "o1" in self._model or "o3" in self._model else "cl100k_base"

        return LLM(
            key=self._api_key,
            url=self._base_url,
            model=self._model,
            token_encoding=token_encoding,
            cache_path=cache_path,
            retry_times=settings.TRANSLATION_MAX_RETRIES,
            retry_interval_seconds=3.0,
            timeout=180.0,
        )
