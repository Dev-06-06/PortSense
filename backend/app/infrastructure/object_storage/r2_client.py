"""Cloudflare R2 S3-compatible object storage client and presigned URL helpers."""

from __future__ import annotations

import logging
import re
from threading import Lock
from typing import Any

from app.core.config import (
    DEFAULT_R2_MAX_PRESIGNED_URL_TTL_SECONDS,
    ObjectStorageSettings,
    get_settings,
)

logger = logging.getLogger(__name__)

_SAFE_SEGMENT_RE = re.compile(r"^[A-Za-z0-9._-]+$")
_SAFE_EXT_RE = re.compile(r"^\.[A-Za-z0-9]{1,10}$")


class ObjectStorageError(RuntimeError):
    """Base error raised by Cloudflare R2 object storage operations."""


class ObjectStorageNotConfiguredError(ObjectStorageError):
    """Raised when R2 object storage is invoked without complete credentials."""


def _sanitize_segment(value: str | None, label: str) -> str:
    cleaned = str(value or "").strip()
    if not cleaned or cleaned in {".", ".."} or not _SAFE_SEGMENT_RE.match(cleaned):
        raise ValueError(f"Invalid {label} for object storage key")
    return cleaned


def _tenant_segment(source: str, user_id: str | None) -> str:
    if source == "user_doc":
        return _sanitize_segment(user_id, "user_id")
    if source == "admin_doc":
        return "admin"
    raise ValueError(f"Unsupported document source for object storage: {source}")


def build_original_key(
    *,
    source: str,
    doc_id: str,
    extension: str,
    user_id: str | None = None,
) -> str:
    """Build an opaque tenant-scoped R2 key for an uploaded original document."""
    tenant = _tenant_segment(source, user_id)
    cleaned_doc_id = _sanitize_segment(doc_id, "doc_id")
    cleaned_ext = str(extension or "").strip().lower()
    if not _SAFE_EXT_RE.match(cleaned_ext):
        raise ValueError("Invalid file extension for object storage key")
    return f"tenants/{tenant}/docs/{cleaned_doc_id}/original{cleaned_ext}"


def build_page_image_key(
    *,
    source: str,
    doc_id: str,
    page_number: int,
    user_id: str | None = None,
) -> str:
    """Build an opaque tenant-scoped R2 key for an extracted PDF page image."""
    if page_number < 1:
        raise ValueError("page_number must be >= 1")
    tenant = _tenant_segment(source, user_id)
    cleaned_doc_id = _sanitize_segment(doc_id, "doc_id")
    return f"tenants/{tenant}/docs/{cleaned_doc_id}/pages/{page_number}.png"


def build_doc_prefix(
    *,
    source: str,
    doc_id: str,
    user_id: str | None = None,
) -> str:
    """Build the R2 prefix containing all objects for a single document."""
    tenant = _tenant_segment(source, user_id)
    cleaned_doc_id = _sanitize_segment(doc_id, "doc_id")
    return f"tenants/{tenant}/docs/{cleaned_doc_id}/"


def build_tenant_prefix(user_id: str) -> str:
    """Build the R2 prefix containing all objects for a single user."""
    tenant = _sanitize_segment(user_id, "user_id")
    return f"tenants/{tenant}/"


class R2ObjectStorageService:
    """S3-compatible Cloudflare R2 client for tenant-scoped document and page storage."""

    def __init__(
        self,
        settings: ObjectStorageSettings | None = None,
        *,
        client: Any | None = None,
    ) -> None:
        self._settings = settings
        self._client = client
        self._lock = Lock()

    @property
    def settings(self) -> ObjectStorageSettings:
        return self._settings if self._settings is not None else get_settings().object_storage

    @property
    def is_configured(self) -> bool:
        if self._client is not None:
            return bool(self.settings.bucket_name or "portsense-docs")
        return self.settings.is_configured

    @property
    def bucket_name(self) -> str:
        name = self.settings.bucket_name
        if name:
            return name
        if self._client is not None:
            return "portsense-docs"
        raise ObjectStorageNotConfiguredError("R2_BUCKET_NAME is not configured")

    def _get_client(self) -> Any:
        if self._client is not None:
            return self._client
        cfg = self.settings
        if not cfg.is_configured:
            raise ObjectStorageNotConfiguredError(
                "Cloudflare R2 object storage is not configured"
            )
        with self._lock:
            if self._client is None:
                import boto3
                from botocore.config import Config

                self._client = boto3.client(
                    "s3",
                    endpoint_url=cfg.endpoint_url,
                    aws_access_key_id=cfg.access_key_id,
                    aws_secret_access_key=cfg.secret_access_key,
                    region_name=cfg.region,
                    config=Config(signature_version="s3v4"),
                )
        return self._client

    def put_bytes(
        self,
        key: str,
        data: bytes,
        *,
        content_type: str = "application/octet-stream",
        metadata: dict[str, str] | None = None,
    ) -> str:
        """Upload raw bytes to R2 under the given tenant-scoped key."""
        cleaned_key = str(key or "").strip().lstrip("/")
        if not cleaned_key:
            raise ValueError("Object key is required")
        client = self._get_client()
        kwargs: dict[str, Any] = {
            "Bucket": self.bucket_name,
            "Key": cleaned_key,
            "Body": data,
            "ContentType": content_type,
        }
        if metadata:
            kwargs["Metadata"] = {str(k): str(v) for k, v in metadata.items()}
        try:
            client.put_object(**kwargs)
        except ObjectStorageError:
            raise
        except Exception as exc:
            raise ObjectStorageError(f"Failed to upload object to R2: {type(exc).__name__}") from exc
        return cleaned_key

    def generate_presigned_url(
        self,
        key: str,
        *,
        expires_in: int | None = None,
        filename: str | None = None,
        inline: bool = True,
    ) -> str:
        """Generate a short-lived GET presigned URL for an R2 object."""
        cleaned_key = str(key or "").strip().lstrip("/")
        if not cleaned_key:
            raise ValueError("Object key is required")
        default_ttl = self.settings.presigned_url_ttl_seconds
        ttl = int(expires_in if expires_in is not None else default_ttl)
        ttl = max(1, min(ttl, DEFAULT_R2_MAX_PRESIGNED_URL_TTL_SECONDS))
        params: dict[str, Any] = {
            "Bucket": self.bucket_name,
            "Key": cleaned_key,
        }
        if filename:
            safe_name = re.sub(r'[^A-Za-z0-9._ -]+', "_", filename).strip() or "document"
            disposition = "inline" if inline else "attachment"
            params["ResponseContentDisposition"] = f'{disposition}; filename="{safe_name}"'
        client = self._get_client()
        try:
            url = client.generate_presigned_url(
                ClientMethod="get_object",
                Params=params,
                ExpiresIn=ttl,
            )
        except ObjectStorageError:
            raise
        except Exception as exc:
            raise ObjectStorageError(
                f"Failed to generate R2 presigned URL: {type(exc).__name__}"
            ) from exc
        return str(url)

    def delete_object(self, key: str) -> None:
        """Delete a single object from R2."""
        cleaned_key = str(key or "").strip().lstrip("/")
        if not cleaned_key:
            return
        client = self._get_client()
        try:
            client.delete_object(Bucket=self.bucket_name, Key=cleaned_key)
        except ObjectStorageError:
            raise
        except Exception as exc:
            raise ObjectStorageError(f"Failed to delete R2 object: {type(exc).__name__}") from exc

    def delete_prefix(self, prefix: str) -> int:
        """Delete all objects under a tenant or document prefix."""
        cleaned_prefix = str(prefix or "").strip().lstrip("/")
        if not cleaned_prefix:
            raise ValueError("Prefix is required")
        client = self._get_client()
        deleted = 0
        continuation_token: str | None = None
        try:
            while True:
                list_kwargs: dict[str, Any] = {
                    "Bucket": self.bucket_name,
                    "Prefix": cleaned_prefix,
                }
                if continuation_token:
                    list_kwargs["ContinuationToken"] = continuation_token
                resp = client.list_objects_v2(**list_kwargs)
                contents = resp.get("Contents") or []
                keys = [{"Key": item["Key"]} for item in contents if item.get("Key")]
                if keys:
                    del_resp = client.delete_objects(
                        Bucket=self.bucket_name,
                        Delete={"Objects": keys, "Quiet": True},
                    )
                    errors = del_resp.get("Errors") or [] if isinstance(del_resp, dict) else []
                    failed_keys = [
                        err["Key"] for err in errors if isinstance(err, dict) and err.get("Key")
                    ]
                    for failed_key in failed_keys:
                        client.delete_object(Bucket=self.bucket_name, Key=failed_key)
                    deleted += len(keys)
                if not resp.get("IsTruncated"):
                    break
                continuation_token = resp.get("NextContinuationToken")
                if not continuation_token:
                    break
        except ObjectStorageError:
            raise
        except Exception as exc:
            raise ObjectStorageError(
                f"Failed to delete R2 objects for prefix: {type(exc).__name__}"
            ) from exc
        return deleted


_service_lock = Lock()
_storage_service: R2ObjectStorageService | None = None


def get_object_storage_service() -> R2ObjectStorageService:
    """Return the shared R2ObjectStorageService instance."""
    global _storage_service
    if _storage_service is not None:
        return _storage_service
    with _service_lock:
        if _storage_service is None:
            _storage_service = R2ObjectStorageService()
        return _storage_service


def reset_object_storage_service() -> None:
    """Reset the cached R2ObjectStorageService singleton (for tests)."""
    global _storage_service
    with _service_lock:
        _storage_service = None
