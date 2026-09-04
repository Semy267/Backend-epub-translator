from pathlib import Path
from app.core.config import settings
from app.providers.base import TranslationProvider, LLM


class DeepSeekProvider(TranslationProvider):
    """
    Provider for DeepSeek models (e.g. deepseek-chat, deepseek-coder).
    Uses DeepSeek native OpenAI-compatible API.
    """

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        base_url: str | None = None,
    ):
        self._api_key = api_key or settings.DEEPSEEK_API_KEY
        self._model = model or settings.DEEPSEEK_MODEL or "deepseek-chat"
        self._base_url = base_url or settings.DEEPSEEK_BASE_URL or "https://api.deepseek.com/v1"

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
                "DeepSeek API Key is not configured. Please supply an API key in project settings or environment."
            )

        return LLM(
            key=self._api_key,
            url=self._base_url,
            model=self._model,
            token_encoding="cl100k_base",
            cache_path=cache_path,
            retry_times=settings.TRANSLATION_MAX_RETRIES,
            retry_interval_seconds=3.0,
            timeout=180.0,
        )
