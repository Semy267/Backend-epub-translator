from typing import TYPE_CHECKING
from app.core.config import settings
from app.core.security_crypto import decrypt_credential
from app.providers.base import TranslationProvider
from app.providers.fallback import FallbackProvider
from app.providers.gemini import GeminiProvider
from app.providers.qwen_nvidia import QwenNvidiaProvider
from app.providers.openai_provider import OpenAIProvider
from app.providers.ollama_provider import OllamaProvider
from app.providers.vllm_provider import VLLMProvider
from app.providers.anthropic_provider import AnthropicProvider
from app.providers.deepseek_provider import DeepSeekProvider

if TYPE_CHECKING:
    from app.models.project import Project


def get_provider(
    provider_name: str | None = None,
    api_key: str | None = None,
    model: str | None = None,
    base_url: str | None = None,
) -> TranslationProvider:
    name = (provider_name or settings.LLM_PROVIDER).lower()

    if name in ["openai", "gpt"]:
        return OpenAIProvider(api_key=api_key, model=model, base_url=base_url)
    elif name in ["ollama"]:
        return OllamaProvider(api_key=api_key, model=model, base_url=base_url)
    elif name in ["vllm"]:
        return VLLMProvider(api_key=api_key, model=model, base_url=base_url)
    elif name in ["anthropic", "claude"]:
        return AnthropicProvider(api_key=api_key, model=model, base_url=base_url)
    elif name in ["deepseek"]:
        return DeepSeekProvider(api_key=api_key, model=model, base_url=base_url)

    gemini_available = bool(settings.GEMINI_API_KEY)
    nvidia_available = bool(settings.NVIDIA_API_KEY)

    if name in ["qwen_nvidia", "nvidia", "qwen"]:
        primary = QwenNvidiaProvider()
        if gemini_available:
            return FallbackProvider(primary=primary, fallback=GeminiProvider())
        return primary
    elif name in ["gemini", "google"]:
        primary = GeminiProvider()
        if nvidia_available:
            return FallbackProvider(primary=primary, fallback=QwenNvidiaProvider())
        return primary
    elif name == "auto":
        if gemini_available and nvidia_available:
            return FallbackProvider(primary=GeminiProvider(), fallback=QwenNvidiaProvider())
        elif nvidia_available:
            return QwenNvidiaProvider()
        else:
            return GeminiProvider()
    else:
        raise ValueError(
            f"Unsupported LLM provider: {name}. Choose 'openai', 'gemini', 'qwen_nvidia', 'ollama', 'vllm', 'anthropic', 'deepseek', or 'auto'."
        )


def get_provider_for_project(project: "Project") -> TranslationProvider:
    """
    Instantiates an LLM provider for a specific project.
    If the project has an encrypted API key / custom provider, decrypts it in-memory.
    Otherwise, cleanly falls back to system configured default provider.
    """
    if project.llm_provider:
        decrypted_key = decrypt_credential(project.encrypted_api_key) if project.encrypted_api_key else None
        return get_provider(
            provider_name=project.llm_provider,
            api_key=decrypted_key,
            model=project.llm_model,
            base_url=project.api_base_url,
        )
    return get_provider()
