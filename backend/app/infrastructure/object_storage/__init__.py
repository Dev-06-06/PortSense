"""Cloudflare R2 S3-compatible object storage infrastructure."""

from app.infrastructure.object_storage.r2_client import (
    ObjectStorageError,
    ObjectStorageNotConfiguredError,
    R2ObjectStorageService,
    build_doc_prefix,
    build_original_key,
    build_page_image_key,
    build_tenant_prefix,
    get_object_storage_service,
    reset_object_storage_service,
)

__all__ = [
    "ObjectStorageError",
    "ObjectStorageNotConfiguredError",
    "R2ObjectStorageService",
    "build_doc_prefix",
    "build_original_key",
    "build_page_image_key",
    "build_tenant_prefix",
    "get_object_storage_service",
    "reset_object_storage_service",
]
