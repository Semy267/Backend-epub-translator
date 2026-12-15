import logging
from pathlib import Path
from urllib.parse import quote
from uuid import UUID

import httpx

from app.core.config import settings
from app.storage.local import LocalStorageBackend

logger = logging.getLogger(__name__)


class SupabaseStorageBackend(LocalStorageBackend):
    """
    Hybrid Supabase Storage + local cache backend.
    Persists permanent files (originals & translated outputs) to a Supabase Storage bucket
    so separate API and Celery Worker containers share the same files.
    Local disk acts as a working cache so callers continue receiving local Path objects.
    """

    def __init__(
        self,
        supabase_url: str | None = None,
        service_key: str | None = None,
        bucket: str | None = None,
        base_path: str | Path | None = None,
    ):
        super().__init__(base_path=base_path)
        self.supabase_url = (supabase_url or settings.SUPABASE_URL).rstrip("/")
        self.service_key = service_key or settings.SUPABASE_SERVICE_ROLE_KEY
        self.bucket = bucket or settings.SUPABASE_STORAGE_BUCKET

        if not self.supabase_url or not self.service_key:
            raise ValueError(
                "SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY must be set for SupabaseStorageBackend"
            )

        self._bucket_verified = False

    def _headers(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        headers = {
            "apikey": self.service_key,
            "Authorization": f"Bearer {self.service_key}",
        }
        if extra:
            headers.update(extra)
        return headers

    def _object_url(self, storage_key: str) -> str:
        encoded_key = quote(storage_key.lstrip("/"), safe="/")
        return f"{self.supabase_url}/storage/v1/object/{self.bucket}/{encoded_key}"

    def _ensure_bucket(self) -> None:
        if self._bucket_verified:
            return
        with httpx.Client(timeout=30.0) as client:
            resp = client.get(
                f"{self.supabase_url}/storage/v1/bucket/{self.bucket}",
                headers=self._headers(),
            )
            if resp.status_code == 200:
                self._bucket_verified = True
                return
            if resp.status_code in (400, 404):
                create_resp = client.post(
                    f"{self.supabase_url}/storage/v1/bucket",
                    headers=self._headers({"Content-Type": "application/json"}),
                    json={"id": self.bucket, "name": self.bucket, "public": False},
                )
                if create_resp.status_code in (200, 201, 409):
                    self._bucket_verified = True
                    return
                raise RuntimeError(
                    f"Failed to create Supabase Storage bucket '{self.bucket}': "
                    f"{create_resp.status_code} {create_resp.text}"
                )
            raise RuntimeError(
                f"Failed to check Supabase Storage bucket '{self.bucket}': "
                f"{resp.status_code} {resp.text}"
            )

    def _upload_file(self, local_file: Path, storage_key: str, content_type: str = "application/epub+zip") -> None:
        self._ensure_bucket()
        data = local_file.read_bytes()
        url = self._object_url(storage_key)
        headers = self._headers(
            {
                "x-upsert": "true",
                "Content-Type": content_type,
            }
        )
        with httpx.Client(timeout=120.0) as client:
            resp = client.post(url, headers=headers, content=data)
            if resp.status_code not in (200, 201):
                raise RuntimeError(
                    f"Supabase Storage upload failed for '{storage_key}': "
                    f"{resp.status_code} {resp.text}"
                )

    def _download_file(self, storage_key: str, target_path: Path) -> bool:
        url = self._object_url(storage_key)
        with httpx.Client(timeout=120.0) as client:
            resp = client.get(url, headers=self._headers())
            if resp.status_code == 404:
                return False
            if resp.status_code != 200:
                raise RuntimeError(
                    f"Supabase Storage download failed for '{storage_key}': "
                    f"{resp.status_code} {resp.text}"
                )
            target_path.parent.mkdir(parents=True, exist_ok=True)
            tmp_part = target_path.with_suffix(target_path.suffix + ".part")
            tmp_part.write_bytes(resp.content)
            tmp_part.replace(target_path)
            return True

    def move_to_permanent(self, temp_path: Path, project_id: UUID, filename: str) -> str:
        rel_key = super().move_to_permanent(temp_path, project_id, filename)
        local_file = super().get_path(rel_key)
        self._upload_file(local_file, rel_key)
        return rel_key

    def save_cover(self, project_id: UUID, content: bytes, ext: str) -> str:
        rel_key = super().save_cover(project_id, content, ext)
        local_file = super().get_path(rel_key)
        mime_map = {
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".png": "image/png",
            ".webp": "image/webp",
            ".gif": "image/gif",
        }
        ctype = mime_map.get(local_file.suffix.lower(), "image/jpeg")
        self._upload_file(local_file, rel_key, content_type=ctype)
        return rel_key

    def get_path(self, storage_key: str) -> Path:
        local_file = super().get_path(storage_key)
        if storage_key and not local_file.exists():
            found = self._download_file(storage_key, local_file)
            if not found:
                logger.warning("Object '%s' not found in Supabase Storage", storage_key)
        return local_file

    def exists(self, storage_key: str) -> bool:
        if not storage_key:
            return False
        if super().exists(storage_key):
            return True
        url = self._object_url(storage_key)
        try:
            with httpx.Client(timeout=30.0) as client:
                resp = client.head(url, headers=self._headers())
                return resp.status_code == 200
        except Exception as exc:
            logger.warning("Supabase Storage exists check failed for '%s': %s", storage_key, exc)
            return False

    def delete(self, storage_key: str) -> None:
        super().delete(storage_key)
        if not storage_key:
            return
        try:
            with httpx.Client(timeout=30.0) as client:
                resp = client.request(
                    "DELETE",
                    f"{self.supabase_url}/storage/v1/object/{self.bucket}",
                    headers=self._headers({"Content-Type": "application/json"}),
                    json={"prefixes": [storage_key.lstrip("/")]},
                )
                if resp.status_code not in (200, 204, 404):
                    logger.warning(
                        "Supabase Storage delete failed for '%s': %s %s",
                        storage_key,
                        resp.status_code,
                        resp.text,
                    )
        except Exception as exc:
            logger.warning("Supabase Storage delete error for '%s': %s", storage_key, exc)
