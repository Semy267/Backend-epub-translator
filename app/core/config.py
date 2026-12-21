from pathlib import Path
from pydantic import BaseModel
from pydantic_settings import BaseSettings, SettingsConfigDict


class ModelPricing(BaseModel):
    input_per_million: float
    cached_input_per_million: float
    output_per_million: float


# Populate pricing by verifying against provider's official documentation
MODEL_PRICING: dict[str, ModelPricing] = {
    "gemini-3.6-flash": ModelPricing(
        input_per_million=0.075,
        cached_input_per_million=0.01875,
        output_per_million=0.30,
    ),
}


def estimate_cost(
    input_tokens: int,
    cached_input_tokens: int,
    output_tokens: int,
    model: str,
) -> float | None:
    pricing = MODEL_PRICING.get(model)
    if not pricing:
        return None
    uncached_input = max(0, input_tokens - cached_input_tokens)
    return (
        uncached_input / 1_000_000 * pricing.input_per_million
        + cached_input_tokens / 1_000_000 * pricing.cached_input_per_million
        + output_tokens / 1_000_000 * pricing.output_per_million
    )


class Settings(BaseSettings):
    DATABASE_URL: str = "sqlite+aiosqlite:///./epub_translator.db"
    DATABASE_SYNC_URL: str = "sqlite:///./epub_translator.db"
    REDIS_URL: str = "redis://localhost:6379/0"

    LLM_PROVIDER: str = "gemini"

    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-3.6-flash"

    NVIDIA_API_KEY: str = ""
    NVIDIA_MODEL: str = "qwen/qwen2.5-72b-instruct"
    NVIDIA_BASE_URL: str = "https://integrate.api.nvidia.com/v1"

    # OpenAI Configuration
    OPENAI_API_KEY: str = ""
    OPENAI_MODEL: str = "gpt-4o-mini"
    OPENAI_BASE_URL: str = "https://api.openai.com/v1"

    # Local LLMs: Ollama & vLLM
    OLLAMA_BASE_URL: str = "http://localhost:11434/v1"
    OLLAMA_MODEL: str = "qwen2.5:7b"

    VLLM_BASE_URL: str = "http://localhost:8000/v1"
    VLLM_MODEL: str = "Qwen/Qwen2.5-7B-Instruct"

    # Additional Cloud: Anthropic & DeepSeek
    ANTHROPIC_API_KEY: str = ""
    ANTHROPIC_MODEL: str = "claude-3-5-sonnet-20241022"
    ANTHROPIC_BASE_URL: str = "https://openrouter.ai/api/v1"

    DEEPSEEK_API_KEY: str = ""
    DEEPSEEK_MODEL: str = "deepseek-chat"
    DEEPSEEK_BASE_URL: str = "https://api.deepseek.com/v1"

    # Security & BYOK Encryption Key
    CREDENTIALS_ENCRYPTION_KEY: str = ""

    # Authentication & JWT Configuration
    JWT_SECRET_KEY: str = "change-this-jwt-secret-in-production-super-secret-key"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24 * 7  # 7 days

    STORAGE_PATH: str = "./storage"
    STORAGE_BACKEND: str = "auto"  # "auto" | "local" | "supabase"
    SUPABASE_URL: str = ""
    SUPABASE_SERVICE_ROLE_KEY: str = ""
    SUPABASE_STORAGE_BUCKET: str = "epub-translator"
    MAX_FILE_SIZE_MB: int = 100

    TRANSLATION_CONCURRENCY: int = 1
    TRANSLATION_MAX_RETRIES: int = 5
    TRANSLATION_MAX_GROUP_TOKENS: int = 2000
    TRANSLATION_TEMPERATURE: float = 0.3

    # Notifications (System-level bot token, with fallback global chat ID for single-user mode)
    TELEGRAM_BOT_TOKEN: str = ""
    TELEGRAM_CHAT_ID: str = ""
    TELEGRAM_NOTIFICATIONS_ENABLED: bool = True
    TELEGRAM_BOT_POLLING: bool = True
    BACKEND_PUBLIC_URL: str = ""

    # Better Auth & Guest Demo Rules
    BETTER_AUTH_SECRET: str = ""
    GUEST_TRANSLATION_CHAR_LIMIT: int = 5000
    GUEST_MAX_FILE_SIZE_MB: int = 10
    GUEST_PROJECT_EXPIRY_HOURS: int = 24
    SUPERADMIN_EMAIL: str = ""
    SUPERADMIN_PASSWORD: str = ""


    # Strict CORS Whitelist
    ALLOWED_ORIGINS: str = (
        "https://frontend-epub-translator-ten.vercel.app,"
        "http://localhost:3000,http://localhost:5173,http://127.0.0.1:3000,http://127.0.0.1:5173"
    )
    ALLOWED_ORIGIN_REGEX: str = r"^https:\/\/frontend-epub-translator.*\.vercel\.app$"

    def get_allowed_origins(self) -> list[str]:
        """Returns parsed list of allowed CORS origins with normalized trailing slashes."""
        if not self.ALLOWED_ORIGINS:
            return [
                "https://frontend-epub-translator-ten.vercel.app",
                "http://localhost:3000",
                "http://localhost:5173",
            ]
        origins = []
        for o in self.ALLOWED_ORIGINS.split(","):
            cleaned = o.strip().rstrip("/")
            if cleaned and cleaned != "*":
                origins.append(cleaned)
        return origins

    model_config = SettingsConfigDict(
        env_file=str(Path(__file__).resolve().parent.parent.parent / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
