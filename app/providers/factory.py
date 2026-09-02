from app.core.config import settings
from app.providers.base import TranslationProvider
from app.providers.fallback import FallbackProvider
from app.providers.gemini import GeminiProvider
from app.providers.qwen_nvidia import QwenNvidiaProvider


def get_provider(provider_name: str | None = None) -> TranslationProvider:
    name = (provider_name or settings.LLM_PROVIDER).lower()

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
        raise ValueError(f"Unsupported LLM provider: {name}. Choose 'gemini', 'qwen_nvidia', or 'auto'.")
