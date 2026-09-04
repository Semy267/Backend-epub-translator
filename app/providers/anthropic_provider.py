from pathlib import Path
from app.core.config import settings
from app.providers.base import TranslationProvider, LLM


class AnthropicProvider(TranslationProvider):
    """
    Provider for Anthropic Claude models (e.g. claude-3-5-sonnet, claude-3-5-haiku).
    Can be routed through an OpenAI-compatible gateway (e.g. OpenRouter, LiteLLM proxy).
    """

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        base_url: str | None = None,
    ):
        self._api_key = api_key or settings.ANTHROPIC_API_KEY
        self._model = model or settings.ANTHROPIC_MODEL or "claude-3-5-sonnet-20241022"
        self._base_url = base_url or settings.ANTHROPIC_BASE_URL or "https://openrouter.ai/api/v1"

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
                "Anthropic API Key is not configured. Please supply an API key in project settings or environment."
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
