from abc import ABC, abstractmethod
from pathlib import Path
import sys

# Ensure epub-ai-translator package path can be found if running in development
translator_pkg_path = Path(__file__).resolve().parent.parent.parent.parent / "epub-ai-translator"
if translator_pkg_path.exists() and str(translator_pkg_path) not in sys.path:
    sys.path.insert(0, str(translator_pkg_path))

from epub_translator import LLM  # noqa: E402


class TranslationProvider(ABC):
    @abstractmethod
    def create_llm(self, cache_path: Path | None = None) -> LLM:
        """
        Return a configured epub_translator.LLM instance.
        cache_path: project-scoped directory for engine LLM cache.
        """
        ...
