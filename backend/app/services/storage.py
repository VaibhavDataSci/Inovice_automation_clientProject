import os
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Optional
from backend.app.config import get_settings


class StorageService(ABC):
    """Abstract base interface for file storage.
    Enables zero-friction migration between local filesystem, AWS S3, Google Cloud Storage, or Azure Blob.
    """

    @abstractmethod
    def save_file(self, content: bytes, filename: str, subfolder: str = "pdfs") -> str:
        """Saves file content and returns the canonical relative storage path/key."""
        pass

    @abstractmethod
    def get_file(self, file_path: str) -> bytes:
        """Retrieves raw file content as bytes."""
        pass

    @abstractmethod
    def delete_file(self, file_path: str) -> bool:
        """Deletes a file from storage. Returns True if deleted, False if not found."""
        pass

    @abstractmethod
    def file_exists(self, file_path: str) -> bool:
        """Checks if a file exists in storage."""
        pass

    @abstractmethod
    def get_absolute_path(self, file_path: str) -> Optional[str]:
        """Returns the local filesystem path if available, or None for cloud backends."""
        pass


class LocalStorageService(StorageService):
    """Local filesystem persistent storage implementation."""

    def __init__(self, base_dir: Optional[str] = None):
        settings = get_settings()
        self.base_dir = Path(base_dir or settings.local_storage_dir).resolve()
        self._ensure_dirs()

    def _ensure_dirs(self) -> None:
        (self.base_dir / "pdfs").mkdir(parents=True, exist_ok=True)
        (self.base_dir / "exports").mkdir(parents=True, exist_ok=True)
        (self.base_dir / "temp").mkdir(parents=True, exist_ok=True)

    def _resolve_path(self, file_path: str) -> Path:
        resolved = (self.base_dir / file_path).resolve()
        # Security check: prevent directory traversal
        if not str(resolved).startswith(str(self.base_dir)):
            raise ValueError(f"Path traversal detected: {file_path}")
        return resolved

    def save_file(self, content: bytes, filename: str, subfolder: str = "pdfs") -> str:
        # Sanitize filename
        safe_filename = Path(filename).name
        target_dir = self.base_dir / subfolder
        target_dir.mkdir(parents=True, exist_ok=True)

        target_file = target_dir / safe_filename
        target_file.write_bytes(content)

        # Return relative storage path
        return f"{subfolder}/{safe_filename}"

    def get_file(self, file_path: str) -> bytes:
        target = self._resolve_path(file_path)
        if not target.is_file():
            raise FileNotFoundError(f"File not found in storage: {file_path}")
        return target.read_bytes()

    def delete_file(self, file_path: str) -> bool:
        try:
            target = self._resolve_path(file_path)
            if target.is_file():
                target.unlink()
                return True
            return False
        except (FileNotFoundError, ValueError):
            return False

    def file_exists(self, file_path: str) -> bool:
        try:
            target = self._resolve_path(file_path)
            return target.is_file()
        except ValueError:
            return False

    def get_absolute_path(self, file_path: str) -> Optional[str]:
        target = self._resolve_path(file_path)
        return str(target) if target.exists() else None


def get_storage_service() -> StorageService:
    """Factory function returning the configured storage backend."""
    settings = get_settings()
    if settings.storage_backend == "local":
        return LocalStorageService(settings.local_storage_dir)
    else:
        # Future cloud storage implementations (e.g. S3StorageService) can be plugged here
        raise NotImplementedError(f"Storage backend '{settings.storage_backend}' is not supported yet.")

