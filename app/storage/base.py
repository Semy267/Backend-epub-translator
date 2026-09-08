from abc import ABC, abstractmethod
from pathlib import Path
from uuid import UUID


class StorageBackend(ABC):
    @abstractmethod
    def save_temp(self, content: bytes, project_id: UUID) -> Path:
        """Save upload content to temp location."""
        ...

    @abstractmethod
    def get_path(self, storage_key: str) -> Path:
        """Return absolute filesystem path for a storage key."""
        ...

    @abstractmethod
    def get_temp_path(self, project_id: UUID) -> Path:
        """Return writable temp path for output or parsing."""
        ...

    @abstractmethod
    def move_to_permanent(self, temp_path: Path, project_id: UUID, filename: str) -> str:
        """Move temp file to permanent location and return storage key."""
        ...

    def save_output(self, project_id: UUID, temp_path: Path) -> str:
        """Save translated output file to permanent storage and return storage key."""
        return self.move_to_permanent(temp_path, project_id, "translated.epub")

    @abstractmethod
    def get_cache_dir(self, project_id: UUID) -> str:
        """Return directory path for engine LLM cache."""
        ...

    @abstractmethod
    def delete(self, storage_key: str) -> None:
        """Delete file by storage key."""
        ...

    @abstractmethod
    def exists(self, storage_key: str) -> bool:
        """Check if storage key exists."""
        ...
