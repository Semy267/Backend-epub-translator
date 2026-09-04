from pathlib import Path
from app.core.config import settings
from app.providers.base import TranslationProvider, LLM


class VLLMProvider(TranslationProvider):
    """
    Provider for self-hosted high-throughput vLLM inference server.
    Uses vLLM OpenAI-compatible endpoint.
    """

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        base_url: str | None = None,
    ):
        self._api_key = api_key or "vllm"
        self._model = model or settings.VLLM_MODEL or "Qwen/Qwen2.5-7B-Instruct"
        self._base_url = base_url or settings.VLLM_BASE_URL or "http://localhost:8000/v1"

    @property
    def api_key(self) -> str:
        return self._api_key

    @property
    def model(self) -> str:
        return self._model

    @property
    def base_url(self) -> str:
        return self._base_url

    def create_llm(self, cache_path: Path | None = None) -> LLM:
        return LLM(
            key=self._api_key,
            url=self._base_url,
            model=self._model,
            token_encoding="cl100k_base",
            cache_path=cache_path,
            retry_times=settings.TRANSLATION_MAX_RETRIES,
            retry_interval_seconds=2.0,
            timeout=180.0,
        )
