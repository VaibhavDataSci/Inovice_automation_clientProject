"""Pluggable file storage abstraction supporting local filesystem, Zoho Catalyst Stratus, and legacy S3/R2."""
from __future__ import annotations

import hashlib
import logging
import re
import threading
import uuid
from abc import ABC, abstractmethod
from pathlib import Path, PurePosixPath
from typing import Any, Callable, Dict, Iterator, Optional, Tuple

from backend.app.config import Settings, get_settings

logger = logging.getLogger("invoice_automation.storage")

_CLIENT_CACHE_LOCK = threading.Lock()
_S3_CLIENT_CACHE: Dict[Tuple[str, str, str], Any] = {}


class StorageConfigurationError(ValueError):
    """Raised when storage backend configuration is incomplete or invalid."""


class StorageOperationError(RuntimeError):
    """Raised on unexpected backend storage I/O failures without leaking credentials."""


def sanitize_filename_stem(filename: str, fallback: str = "file") -> str:
    """Sanitize a user-provided filename stem into safe ASCII characters."""
    stem = Path(filename or fallback).stem
    cleaned = re.sub(r"[^A-Za-z0-9\-_]", "_", stem).strip("._")
    return cleaned[:100] or fallback


def normalize_object_key(file_path: str) -> str:
    """Validate and normalize a relative object key, blocking path traversal."""
    if not file_path or not isinstance(file_path, str):
        raise ValueError("Path traversal detected: empty storage key")

    cleaned = file_path.strip().replace("\\", "/")
    if cleaned.startswith("/") or "\x00" in cleaned:
        raise ValueError(f"Path traversal detected: {file_path}")

    parts = [part for part in cleaned.split("/") if part]
    if not parts or any(part in {".", ".."} for part in parts):
        raise ValueError(f"Path traversal detected: {file_path}")

    return "/".join(parts)


def _is_not_found_client_error(exc: Exception) -> bool:
    resp = getattr(exc, "response", None) or {}
    code = str(resp.get("Error", {}).get("Code", ""))
    http_status = resp.get("ResponseMetadata", {}).get("HTTPStatusCode")
    return code in {"404", "NoSuchKey", "NotFound", "NoSuchBucket"} or http_status == 404


def _is_catalyst_not_found(exc: Exception) -> bool:
    status_code = getattr(exc, "http_status_code", None)
    code = str(getattr(exc, "error_code", "") or "").upper()
    msg = str(exc).upper()
    return (
        status_code == 404
        or "NOT_FOUND" in code
        or "NO_SUCH_KEY" in code
        or "KEY_NOT_FOUND" in code
        or "OBJECT NOT FOUND" in msg
    )


class StorageService(ABC):
    """Abstract base interface for private file storage (Local filesystem or Catalyst Stratus)."""

    @abstractmethod
    def save_file(
        self,
        content: bytes,
        filename: str,
        subfolder: str = "pdfs",
        content_type: Optional[str] = None,
    ) -> str:
        """Save file bytes and return canonical relative storage path/object key."""

    @abstractmethod
    def get_file(self, file_path: str) -> bytes:
        """Retrieve complete file contents as bytes."""

    def open_stream(
        self,
        file_path: str,
        chunk_size: int = 65536,
    ) -> Tuple[Iterator[bytes], Optional[int]]:
        """Return (byte_chunk_iterator, optional_content_length) for streaming downloads."""
        data = self.get_file(file_path)

        def _single_chunk() -> Iterator[bytes]:
            for i in range(0, len(data), chunk_size):
                yield data[i : i + chunk_size]

        return _single_chunk(), len(data)

    @abstractmethod
    def delete_file(self, file_path: str) -> bool:
        """Delete a stored file/object. Return True if deleted, False if missing."""

    @abstractmethod
    def file_exists(self, file_path: str) -> bool:
        """Check whether a stored file/object exists."""

    @abstractmethod
    def get_absolute_path(self, file_path: str) -> Optional[str]:
        """Return local filesystem path if local, or None for object-storage backends."""

    def check_health(self) -> Tuple[bool, Optional[str]]:
        """Check storage readiness. Returns (initialized, optional_safe_location)."""
        return True, None

    def save_invoice_pdf(
        self,
        *,
        invoice_id: str,
        content: bytes,
        original_filename: str,
    ) -> str:
        """Persist an uploaded invoice PDF using backend-appropriate key layout."""
        clean_stem = sanitize_filename_stem(original_filename, fallback="invoice")
        unique_name = f"{uuid.uuid4().hex[:12]}_{clean_stem}.pdf"
        return self.save_file(
            content=content,
            filename=unique_name,
            subfolder="pdfs",
            content_type="application/pdf",
        )

    def save_product_export(self, *, batch_id: str, content: bytes, filename: str) -> str:
        """Persist a generated 29-column product Excel export."""
        return self.save_file(
            content=content,
            filename=filename,
            subfolder="exports",
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

    def save_store_export(self, *, batch_id: str, content: bytes, filename: str) -> str:
        """Persist a generated 18-column supplier/store Excel export."""
        return self.save_file(
            content=content,
            filename=filename,
            subfolder="store_exports",
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

    def save_raw_ocr_json(self, *, invoice_id: str, content: bytes) -> str:
        """Persist full OCR payload JSON for audit provenance."""
        clean_id = normalize_object_key(invoice_id)
        return self.save_file(
            content=content,
            filename="raw_ocr.json",
            subfolder=f"invoices/{clean_id}",
            content_type="application/json",
        )


class LocalStorageService(StorageService):
    """Local filesystem persistent storage implementation (dev & unit tests)."""

    def __init__(self, base_dir: Optional[str] = None):
        settings = get_settings()
        self.base_dir = Path(base_dir or settings.local_storage_dir).resolve()
        self._ensure_dirs()

    def _ensure_dirs(self) -> None:
        (self.base_dir / "pdfs").mkdir(parents=True, exist_ok=True)
        (self.base_dir / "exports").mkdir(parents=True, exist_ok=True)
        (self.base_dir / "store_exports").mkdir(parents=True, exist_ok=True)
        (self.base_dir / "temp").mkdir(parents=True, exist_ok=True)

    def _resolve_path(self, file_path: str) -> Path:
        normalized = normalize_object_key(file_path)
        resolved = (self.base_dir / normalized).resolve()
        if not resolved.is_relative_to(self.base_dir):
            raise ValueError(f"Path traversal detected: {file_path}")
        return resolved

    def save_file(
        self,
        content: bytes,
        filename: str,
        subfolder: str = "pdfs",
        content_type: Optional[str] = None,
    ) -> str:
        safe_filename = Path(filename).name
        if not safe_filename or safe_filename in {".", ".."}:
            raise ValueError(f"Invalid filename: {filename}")
        safe_subfolder = normalize_object_key(subfolder)
        target_dir = self.base_dir / safe_subfolder
        target_dir.mkdir(parents=True, exist_ok=True)

        target_file = self._resolve_path(f"{safe_subfolder}/{safe_filename}")
        target_file.write_bytes(content)

        return f"{safe_subfolder}/{safe_filename}"

    def get_file(self, file_path: str) -> bytes:
        target = self._resolve_path(file_path)
        if not target.is_file():
            raise FileNotFoundError(f"File not found in storage: {file_path}")
        return target.read_bytes()

    def open_stream(
        self,
        file_path: str,
        chunk_size: int = 65536,
    ) -> Tuple[Iterator[bytes], Optional[int]]:
        target = self._resolve_path(file_path)
        if not target.is_file():
            raise FileNotFoundError(f"File not found in storage: {file_path}")
        size = target.stat().st_size

        def _file_chunks() -> Iterator[bytes]:
            with target.open("rb") as fh:
                while True:
                    chunk = fh.read(chunk_size)
                    if not chunk:
                        break
                    yield chunk

        return _file_chunks(), size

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

    def check_health(self) -> Tuple[bool, Optional[str]]:
        initialized = self.base_dir.exists() and (self.base_dir / "pdfs").exists()
        return initialized, None


class CatalystStratusStorageService(StorageService):
    """Private Zoho Catalyst CloudScale Stratus object storage service."""

    def __init__(
        self,
        *,
        bucket_name: str,
        app_provider: Optional[Callable[[], Any]] = None,
    ):
        clean_bucket = (bucket_name or "").strip()
        if not clean_bucket:
            raise StorageConfigurationError(
                "CATALYST_STRATUS_BUCKET must be configured when STORAGE_BACKEND=catalyst_stratus."
            )
        self.bucket_name = clean_bucket
        self._app_provider = app_provider

    @classmethod
    def from_settings(cls, settings: Settings) -> "CatalystStratusStorageService":
        return cls(bucket_name=settings.catalyst_stratus_bucket or "")

    def _get_bucket(self) -> Any:
        if self._app_provider is not None:
            app = self._app_provider()
        else:
            from backend.app.services.catalyst_context import get_active_catalyst_app

            app = get_active_catalyst_app()
        return app.stratus().bucket(self.bucket_name)

    def save_invoice_pdf(
        self,
        *,
        invoice_id: str,
        content: bytes,
        original_filename: str,
    ) -> str:
        clean_stem = sanitize_filename_stem(original_filename, fallback="invoice")
        unique_name = f"{uuid.uuid4().hex[:12]}_{clean_stem}.pdf"
        return self.save_file(
            content=content,
            filename=unique_name,
            subfolder=f"invoices/{normalize_object_key(invoice_id)}",
            content_type="application/pdf",
        )

    def save_product_export(self, *, batch_id: str, content: bytes, filename: str) -> str:
        clean_id = normalize_object_key(batch_id)
        return self.save_file(
            content=content,
            filename=f"{clean_id}.xlsx",
            subfolder="exports/products",
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

    def save_store_export(self, *, batch_id: str, content: bytes, filename: str) -> str:
        clean_id = normalize_object_key(batch_id)
        return self.save_file(
            content=content,
            filename=f"{clean_id}.xlsx",
            subfolder="exports/stores",
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

    def save_file(
        self,
        content: bytes,
        filename: str,
        subfolder: str = "pdfs",
        content_type: Optional[str] = None,
    ) -> str:
        safe_filename = PurePosixPath(filename.replace("\\", "/")).name
        if not safe_filename or safe_filename in {".", ".."}:
            raise ValueError(f"Invalid filename: {filename}")
        safe_subfolder = normalize_object_key(subfolder)
        object_key = normalize_object_key(f"{safe_subfolder}/{safe_filename}")

        try:
            bucket = self._get_bucket()
            options: Dict[str, Any] = {
                "overwrite": "true",
                "content_type": content_type or "application/octet-stream",
            }
            bucket.put_object(object_key, content, options)
            return object_key
        except Exception as exc:
            logger.error("Failed uploading object '%s' to Catalyst Stratus: %s", object_key, type(exc).__name__)
            raise StorageOperationError(
                f"Failed to store object '{object_key}' in Catalyst Stratus."
            ) from exc

    def get_file(self, file_path: str) -> bytes:
        object_key = normalize_object_key(file_path)
        try:
            bucket = self._get_bucket()
            data = bucket.get_object(object_key)
            if isinstance(data, bytes):
                return data
            if isinstance(data, bytearray):
                return bytes(data)
            if hasattr(data, "read"):
                return data.read()
            return bytes(data)
        except Exception as exc:
            if _is_catalyst_not_found(exc):
                raise FileNotFoundError(f"Object not found in Catalyst Stratus: {object_key}") from exc
            logger.error("Failed reading object '%s' from Catalyst Stratus: %s", object_key, type(exc).__name__)
            raise StorageOperationError(
                f"Failed to read object '{object_key}' from Catalyst Stratus."
            ) from exc

    def delete_file(self, file_path: str) -> bool:
        try:
            object_key = normalize_object_key(file_path)
        except ValueError:
            return False

        if not self.file_exists(object_key):
            return False

        try:
            bucket = self._get_bucket()
            bucket.delete_object(object_key)
            return True
        except Exception as exc:
            if _is_catalyst_not_found(exc):
                return False
            logger.error("Failed deleting object '%s' from Catalyst Stratus: %s", object_key, type(exc).__name__)
            raise StorageOperationError(
                f"Failed to delete object '{object_key}' from Catalyst Stratus."
            ) from exc

    def file_exists(self, file_path: str) -> bool:
        try:
            object_key = normalize_object_key(file_path)
        except ValueError:
            return False

        try:
            bucket = self._get_bucket()
            return bool(bucket.head_object(object_key, throw_err=False))
        except Exception as exc:
            if _is_catalyst_not_found(exc):
                return False
            logger.error("Failed checking object '%s' existence in Stratus: %s", object_key, type(exc).__name__)
            raise StorageOperationError(
                f"Failed to check object '{object_key}' in Catalyst Stratus."
            ) from exc

    def get_absolute_path(self, file_path: str) -> Optional[str]:
        return None

    def check_health(self) -> Tuple[bool, Optional[str]]:
        try:
            bucket = self._get_bucket()
            details = bucket.get_details()
            return bool(details), None
        except Exception as exc:
            logger.warning("Catalyst Stratus health check failed: %s", type(exc).__name__)
            return False, None


class S3StorageService(StorageService):
    """Legacy S3-compatible object storage (retained only for offline R2->Stratus migration)."""

    def __init__(
        self,
        *,
        bucket_name: str,
        endpoint_url: str,
        access_key_id: Optional[str] = None,
        secret_access_key: Optional[str] = None,
        region: str = "auto",
        client: Optional[Any] = None,
    ):
        clean_bucket = (bucket_name or "").strip()
        clean_endpoint = (endpoint_url or "").strip().rstrip("/")
        if not clean_bucket:
            raise StorageConfigurationError("R2_BUCKET_NAME must be configured when STORAGE_BACKEND=r2.")
        if not clean_endpoint:
            raise StorageConfigurationError(
                "R2_ENDPOINT_URL or R2_ACCOUNT_ID must be configured when STORAGE_BACKEND=r2."
            )

        self.bucket_name = clean_bucket
        self.endpoint_url = clean_endpoint
        self.region = (region or "auto").strip() or "auto"

        if client is not None:
            self._client = client
        else:
            clean_key = (access_key_id or "").strip()
            clean_secret = (secret_access_key or "").strip()
            if not clean_key or not clean_secret:
                raise StorageConfigurationError(
                    "R2_ACCESS_KEY_ID and R2_SECRET_ACCESS_KEY must be configured when STORAGE_BACKEND=r2."
                )
            self._client = self._get_or_create_client(
                endpoint_url=self.endpoint_url,
                access_key_id=clean_key,
                secret_access_key=clean_secret,
                region=self.region,
            )

    @staticmethod
    def _get_or_create_client(
        *,
        endpoint_url: str,
        access_key_id: str,
        secret_access_key: str,
        region: str,
    ) -> Any:
        import boto3
        from botocore.config import Config as BotoConfig

        cred_digest = hashlib.sha256(f"{access_key_id}:{secret_access_key}".encode("utf-8")).hexdigest()
        cache_key = (endpoint_url, region, cred_digest)
        with _CLIENT_CACHE_LOCK:
            cached = _S3_CLIENT_CACHE.get(cache_key)
            if cached is not None:
                return cached
            client = boto3.client(
                "s3",
                endpoint_url=endpoint_url,
                aws_access_key_id=access_key_id,
                aws_secret_access_key=secret_access_key,
                region_name=region,
                config=BotoConfig(
                    signature_version="s3v4",
                    s3={"addressing_style": "path"},
                    retries={"max_attempts": 3, "mode": "standard"},
                ),
            )
            _S3_CLIENT_CACHE[cache_key] = client
            return client

    @classmethod
    def from_settings(cls, settings: Settings) -> "S3StorageService":
        endpoint = (settings.r2_endpoint_url or "").strip()
        if not endpoint and settings.r2_account_id:
            endpoint = f"https://{settings.r2_account_id.strip()}.r2.cloudflarestorage.com"
        return cls(
            bucket_name=settings.r2_bucket_name or "",
            endpoint_url=endpoint,
            access_key_id=settings.r2_access_key_id,
            secret_access_key=settings.r2_secret_access_key,
            region=settings.r2_region or "auto",
        )

    def save_invoice_pdf(
        self,
        *,
        invoice_id: str,
        content: bytes,
        original_filename: str,
    ) -> str:
        clean_stem = sanitize_filename_stem(original_filename, fallback="invoice")
        unique_name = f"{uuid.uuid4().hex[:12]}_{clean_stem}.pdf"
        return self.save_file(
            content=content,
            filename=unique_name,
            subfolder=f"invoices/{normalize_object_key(invoice_id)}",
            content_type="application/pdf",
        )

    def save_product_export(self, *, batch_id: str, content: bytes, filename: str) -> str:
        clean_id = normalize_object_key(batch_id)
        return self.save_file(
            content=content,
            filename=f"{clean_id}.xlsx",
            subfolder="exports/products",
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

    def save_store_export(self, *, batch_id: str, content: bytes, filename: str) -> str:
        clean_id = normalize_object_key(batch_id)
        return self.save_file(
            content=content,
            filename=f"{clean_id}.xlsx",
            subfolder="exports/stores",
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

    def save_file(
        self,
        content: bytes,
        filename: str,
        subfolder: str = "pdfs",
        content_type: Optional[str] = None,
    ) -> str:
        safe_filename = PurePosixPath(filename.replace("\\", "/")).name
        if not safe_filename or safe_filename in {".", ".."}:
            raise ValueError(f"Invalid filename: {filename}")
        safe_subfolder = normalize_object_key(subfolder)
        object_key = normalize_object_key(f"{safe_subfolder}/{safe_filename}")

        try:
            self._client.put_object(
                Bucket=self.bucket_name,
                Key=object_key,
                Body=content,
                ContentType=content_type or "application/octet-stream",
            )
            return object_key
        except Exception as exc:
            logger.error("Failed uploading object '%s' to S3 storage: %s", object_key, type(exc).__name__)
            raise StorageOperationError(f"Failed to store object '{object_key}' in object storage.") from exc

    def get_file(self, file_path: str) -> bytes:
        object_key = normalize_object_key(file_path)
        try:
            resp = self._client.get_object(Bucket=self.bucket_name, Key=object_key)
            body = resp["Body"]
            try:
                return body.read()
            finally:
                if hasattr(body, "close"):
                    body.close()
        except Exception as exc:
            if _is_not_found_client_error(exc):
                raise FileNotFoundError(f"Object not found in S3 storage: {object_key}") from exc
            logger.error("Failed reading object '%s' from S3 storage: %s", object_key, type(exc).__name__)
            raise StorageOperationError(f"Failed to read object '{object_key}' from object storage.") from exc

    def open_stream(
        self,
        file_path: str,
        chunk_size: int = 65536,
    ) -> Tuple[Iterator[bytes], Optional[int]]:
        object_key = normalize_object_key(file_path)
        try:
            resp = self._client.get_object(Bucket=self.bucket_name, Key=object_key)
        except Exception as exc:
            if _is_not_found_client_error(exc):
                raise FileNotFoundError(f"Object not found in S3 storage: {object_key}") from exc
            logger.error("Failed streaming object '%s' from S3 storage: %s", object_key, type(exc).__name__)
            raise StorageOperationError(f"Failed to stream object '{object_key}' from object storage.") from exc

        body = resp["Body"]
        content_length = resp.get("ContentLength")

        def _s3_chunks() -> Iterator[bytes]:
            try:
                if hasattr(body, "iter_chunks"):
                    for chunk in body.iter_chunks(chunk_size=chunk_size):
                        if chunk:
                            yield chunk
                else:
                    while True:
                        chunk = body.read(chunk_size)
                        if not chunk:
                            break
                        yield chunk
            finally:
                if hasattr(body, "close"):
                    body.close()

        return _s3_chunks(), (int(content_length) if content_length is not None else None)

    def delete_file(self, file_path: str) -> bool:
        try:
            object_key = normalize_object_key(file_path)
        except ValueError:
            return False

        if not self.file_exists(object_key):
            return False

        try:
            self._client.delete_object(Bucket=self.bucket_name, Key=object_key)
            return True
        except Exception as exc:
            if _is_not_found_client_error(exc):
                return False
            logger.error("Failed deleting object '%s' from S3 storage: %s", object_key, type(exc).__name__)
            raise StorageOperationError(f"Failed to delete object '{object_key}' from object storage.") from exc

    def file_exists(self, file_path: str) -> bool:
        try:
            object_key = normalize_object_key(file_path)
        except ValueError:
            return False

        try:
            self._client.head_object(Bucket=self.bucket_name, Key=object_key)
            return True
        except Exception as exc:
            if _is_not_found_client_error(exc):
                return False
            logger.error("Failed checking object '%s' existence: %s", object_key, type(exc).__name__)
            raise StorageOperationError(f"Failed to check object '{object_key}' in object storage.") from exc

    def get_absolute_path(self, file_path: str) -> Optional[str]:
        return None

    def check_health(self) -> Tuple[bool, Optional[str]]:
        try:
            self._client.head_bucket(Bucket=self.bucket_name)
            return True, None
        except Exception as exc:
            logger.warning("S3 bucket health check failed: %s", type(exc).__name__)
            return False, None


def clear_s3_client_cache() -> None:
    """Clear cached boto3 S3 clients (for test isolation)."""
    with _CLIENT_CACHE_LOCK:
        _S3_CLIENT_CACHE.clear()


def get_storage_service() -> StorageService:
    """Factory returning the configured storage backend ('local', 'catalyst_stratus', or legacy 'r2')."""
    settings = get_settings()
    backend = (settings.storage_backend or "local").strip().lower()
    if backend == "local":
        return LocalStorageService(settings.local_storage_dir)
    if backend in {"catalyst_stratus", "stratus"}:
        return CatalystStratusStorageService.from_settings(settings)
    if backend in {"r2", "s3"}:
        return S3StorageService.from_settings(settings)
    raise StorageConfigurationError(
        f"Unsupported storage backend '{settings.storage_backend}'. Expected 'local' or 'catalyst_stratus'."
    )
