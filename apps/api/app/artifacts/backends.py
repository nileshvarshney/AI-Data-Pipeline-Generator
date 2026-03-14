from __future__ import annotations

from pathlib import Path

from app.artifacts.base import ArtifactStorageBackend
from app.core.config import get_settings


class LocalFilesystemArtifactBackend(ArtifactStorageBackend):
    backend_name = "local_fs"

    def __init__(self, root_dir: str | None = None) -> None:
        settings = get_settings()
        base = root_dir or settings.artifact_storage_dir
        self.root = Path(base).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def write_text(self, *, bundle_id: str, relative_path: str, content: str) -> str:
        safe_path = relative_path.strip().lstrip("/")
        destination = self.root / bundle_id / safe_path
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(content, encoding="utf-8")
        return str(destination)
