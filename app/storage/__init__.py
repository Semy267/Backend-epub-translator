"""Storage package for EPUB Translator."""
from app.storage.base import StorageBackend
from app.storage.local import LocalStorageBackend

__all__ = ["StorageBackend", "LocalStorageBackend"]
