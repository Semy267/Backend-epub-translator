from pathlib import Path
import logging
from app.providers.base import TranslationProvider, LLM
from epub_translator.llm.types import Message

logger = logging.getLogger("epub_translator.fallback")


class FallbackContext:
    def __init__(self, primary_ctx, fallback_ctx):
        self._primary_ctx = primary_ctx
        self._fallback_ctx = fallback_ctx

    def __enter__(self):
        self._primary_ctx.__enter__()
        self._fallback_ctx.__enter__()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self._primary_ctx.__exit__(exc_type, exc_val, exc_tb)
        self._fallback_ctx.__exit__(exc_type, exc_val, exc_tb)

    def request(
        self,
        input: str | list[Message],
        max_tokens: int | None = None,
        temperature: float | None = None,
        top_p: float | None = None,
    ) -> str:
        try:
            return self._primary_ctx.request(
                input=input,
                max_tokens=max_tokens,
                temperature=temperature,
                top_p=top_p,
            )
        except Exception as e:
            err_msg = str(e).lower()
            if (
                "429" in err_msg
                or "resource_exhausted" in err_msg
                or "quota" in err_msg
                or "rate limit" in err_msg
                or "limit: 20" in err_msg
                or "limit: 5" in err_msg
            ):
                logger.warning(
                    f"Primary LLM provider hit rate limit/quota error ({e}). Automatically switching to fallback LLM provider..."
                )
                return self._fallback_ctx.request(
                    input=input,
                    max_tokens=max_tokens,
                    temperature=temperature,
                    top_p=top_p,
                )
            raise e


class FallbackLLM(LLM):
    def __init__(self, primary_llm: LLM, fallback_llm: LLM):
        self._primary = primary_llm
        self._fallback = fallback_llm

    @property
    def encoding(self):
        return self._primary.encoding

    @property
    def _encoding(self):
        return self._primary.encoding

    def template(self, template_name: str):
        return self._primary.template(template_name)

    def context(self, cache_seed_content: str | None = None):
        primary_ctx = self._primary.context(cache_seed_content)
        fallback_ctx = self._fallback.context(cache_seed_content)
        return FallbackContext(primary_ctx, fallback_ctx)

    def request(
        self,
        input: str | list[Message],
        max_tokens: int | None = None,
        temperature: float | None = None,
        top_p: float | None = None,
    ) -> str:
        try:
            return self._primary.request(
                input=input,
                max_tokens=max_tokens,
                temperature=temperature,
                top_p=top_p,
            )
        except Exception as e:
            err_msg = str(e).lower()
            if (
                "429" in err_msg
                or "resource_exhausted" in err_msg
                or "quota" in err_msg
                or "rate limit" in err_msg
                or "limit: 20" in err_msg
                or "limit: 5" in err_msg
            ):
                logger.warning(
                    f"Primary provider hit rate limit/quota error ({e}). Automatically switching to fallback LLM provider..."
                )
                return self._fallback.request(
                    input=input,
                    max_tokens=max_tokens,
                    temperature=temperature,
                    top_p=top_p,
                )
            raise e

    @property
    def input_tokens(self) -> int:
        return self._primary.input_tokens + self._fallback.input_tokens

    @property
    def output_tokens(self) -> int:
        return self._primary.output_tokens + self._fallback.output_tokens

    @property
    def input_cache_tokens(self) -> int:
        return self._primary.input_cache_tokens + self._fallback.input_cache_tokens

    @property
    def total_tokens(self) -> int:
        return self._primary.total_tokens + self._fallback.total_tokens


class FallbackProvider(TranslationProvider):
    def __init__(self, primary: TranslationProvider, fallback: TranslationProvider):
        self._primary = primary
        self._fallback = fallback

    def create_llm(self, cache_path: Path | None = None) -> LLM:
        primary_llm = self._primary.create_llm(cache_path=cache_path)
        fallback_llm = self._fallback.create_llm(cache_path=cache_path)
        return FallbackLLM(primary_llm=primary_llm, fallback_llm=fallback_llm)
