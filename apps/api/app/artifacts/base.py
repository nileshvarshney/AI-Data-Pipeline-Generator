from __future__ import annotations

from abc import ABC, abstractmethod


class ArtifactStorageBackend(ABC):
    backend_name: str

    @abstractmethod
    def write_text(self, *, bundle_id: str, relative_path: str, content: str) -> str:
        raise NotImplementedError
