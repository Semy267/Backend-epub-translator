import re
import shutil
from pathlib import Path
from uuid import UUID
from app.core.config import settings
from app.storage.base import StorageBackend


def _sanitize_storage_filename(filename: str, default: str = "original.epub") -> str:
    raw = Path(filename).name
    stem = Path(raw).stem
    suffix = Path(raw).suffix.lower() or ".epub"
    clean_stem = re.sub(r"[^A-Za-z0-9._-]+", "_", stem).strip("._-")
    clean_suffix = re.sub(r"[^A-Za-z0-9.]+", "", suffix) or ".epub"
    if not clean_stem:
        clean_stem = Path(default).stem
    return f"{clean_stem[:120]}{clean_suffix}"


class LocalStorageBackend(StorageBackend):
    def __init__(self, base_path: str | Path | None = None):
        self.base_path = Path(base_path or settings.STORAGE_PATH).resolve()
        self.originals_dir = self.base_path / "originals"
        self.outputs_dir = self.base_path / "outputs"
        self.covers_dir = self.base_path / "covers"
        self.cache_dir = self.base_path / "cache"
        self.temp_dir = self.base_path / "temp"

        for directory in [self.originals_dir, self.outputs_dir, self.covers_dir, self.cache_dir, self.temp_dir]:
            directory.mkdir(parents=True, exist_ok=True)

    def save_temp(self, content: bytes, project_id: UUID) -> Path:
        proj_temp = self.temp_dir / str(project_id)
        proj_temp.mkdir(parents=True, exist_ok=True)
        temp_file = proj_temp / "upload.epub"
        temp_file.write_bytes(content)
        return temp_file

    def get_path(self, storage_key: str) -> Path:
        return (self.base_path / storage_key).resolve()

    def get_temp_path(self, project_id: UUID) -> Path:
        proj_temp = self.temp_dir / str(project_id)
        proj_temp.mkdir(parents=True, exist_ok=True)
        return proj_temp / "working.epub"

    def move_to_permanent(self, temp_path: Path, project_id: UUID, filename: str) -> str:
        if filename.startswith("output_") or filename == "translated.epub":
            target_dir = self.outputs_dir / str(project_id)
            target_dir.mkdir(parents=True, exist_ok=True)
            target_file = target_dir / "translated.epub"
            rel_key = f"outputs/{project_id}/translated.epub"
        else:
            target_dir = self.originals_dir / str(project_id)
            target_dir.mkdir(parents=True, exist_ok=True)
            safe_name = _sanitize_storage_filename(filename)
            target_file = target_dir / safe_name
            rel_key = f"originals/{project_id}/{safe_name}"

        shutil.move(str(temp_path), str(target_file))
        return rel_key

    def save_output(self, project_id: UUID, temp_path: Path) -> str:
        return self.move_to_permanent(temp_path, project_id, "translated.epub")

    def save_cover(self, project_id: UUID, content: bytes, ext: str) -> str:
        clean_ext = ext if ext.startswith(".") else f".{ext}"
        target_dir = self.covers_dir / str(project_id)
        target_dir.mkdir(parents=True, exist_ok=True)
        for old in target_dir.glob("cover.*"):
            old.unlink(missing_ok=True)
        target_file = target_dir / f"cover{clean_ext.lower()}"
        target_file.write_bytes(content)
        return f"covers/{project_id}/cover{clean_ext.lower()}"

    def get_cache_dir(self, project_id: UUID) -> str:
        proj_cache = self.cache_dir / str(project_id)
        proj_cache.mkdir(parents=True, exist_ok=True)
        return str(proj_cache.resolve())

    def delete(self, storage_key: str) -> None:
        if not storage_key:
            return
        target = self.get_path(storage_key)
        if target.exists():
            if target.is_file():
                target.unlink()
            elif target.is_dir():
                shutil.rmtree(target)

    def exists(self, storage_key: str) -> bool:
        if not storage_key:
            return False
        return self.get_path(storage_key).exists()
