import sys
from pathlib import Path

# Add backend and epub-ai-translator to sys.path
backend_path = Path(__file__).resolve().parent.parent
engine_path = backend_path.parent / "epub-ai-translator"
sys.path.insert(0, str(backend_path))
sys.path.insert(0, str(engine_path))

from app.core.config import settings
from epub_translator import LLM
from epub_translator.llm.types import Message, MessageRole


def main():
    print("Verifying Qwen / NVIDIA NIM API compatibility...")
    print(f"Base URL: {settings.NVIDIA_BASE_URL}")
    print(f"Model: {settings.NVIDIA_MODEL}")

    if not settings.NVIDIA_API_KEY:
        print("ERROR: NVIDIA_API_KEY is not set in environment or .env file.")
        sys.exit(1)

    llm = LLM(
        key=settings.NVIDIA_API_KEY,
        url=settings.NVIDIA_BASE_URL,
        model=settings.NVIDIA_MODEL,
        token_encoding="cl100k_base",
        cache_path=None,
    )

    try:
        response = llm.request(
            input=[
                Message(role=MessageRole.SYSTEM, message="You are a translator."),
                Message(role=MessageRole.USER, message="Translate to Indonesian: Hello, world."),
            ]
        )
        print("\nSuccess! Qwen / NVIDIA NIM response:")
        print(f"Response text: {response.strip()}")
        print(f"Input tokens: {llm.input_tokens}")
        print(f"Output tokens: {llm.output_tokens}")
        print(f"Total tokens: {llm.total_tokens}")
    except Exception as e:
        print(f"\nNVIDIA NIM API verification failed: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
