"""Storage package for EPUB Translator."""
from app.core.config import settings
from app.storage.base import StorageBackend
from app.storage.local import LocalStorageBackend
from app.storage.supabase import SupabaseStorageBackend


def get_storage_backend() -> StorageBackend:
    mode = (settings.STORAGE_BACKEND or "auto").strip().lower()
    if mode == "supabase":
        return SupabaseStorageBackend()
    if mode == "local":
        return LocalStorageBackend()
    if settings.SUPABASE_URL and settings.SUPABASE_SERVICE_ROLE_KEY:
        return SupabaseStorageBackend()
    return LocalStorageBackend()


__all__ = [
    "StorageBackend",
    "LocalStorageBackend",
    "SupabaseStorageBackend",
    "get_storage_backend",
]