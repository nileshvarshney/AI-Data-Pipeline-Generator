from __future__ import annotations

from app.artifacts.backends import LocalFilesystemArtifactBackend
from app.artifacts.base import ArtifactStorageBackend


class ArtifactStorageManager:
    def __init__(self) -> None:
        self._backends: dict[str, ArtifactStorageBackend] = {}

    def get(self, backend: str) -> ArtifactStorageBackend:
        if backend == "local_fs":
            return LocalFilesystemArtifactBackend()
        instance = self._backends.get(backend)
        if instance is None:
            raise ValueError("artifact_storage_backend_not_supported")
        return instance


artifact_storage_manager = ArtifactStorageManager()
