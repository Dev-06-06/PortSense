"""Admin-only RAG ingestion and deletion router protected by database-backed RBAC."""

from __future__ import annotations

import asyncio
import logging
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile, status

from app.auth.verify_token import require_admin
from app.core.security.rbac import normalize_role
from app.infrastructure.object_storage import (
	ObjectStorageError,
	ObjectStorageNotConfiguredError,
	build_doc_prefix,
	get_object_storage_service,
)
from app.infrastructure.observability.audit import emit_audit_event
from app.rag import vector_search as rag_service
from app.rag.document_upload import upload_document

router = APIRouter(tags=["admin-rag"])
logger = logging.getLogger(__name__)


@router.post("/admin/upload-doc")
async def upload_admin_document(
	file: UploadFile = File(...),
	ticker: str = Form(...),
	company: str = Form(...),
	document_type: Literal[
		"annual_report",
		"quarterly_report",
		"earnings_call",
		"presentation",
		"faq",
		"policy",
	] = Form(...),
	job_id: str | None = Form(None),
	current_user: dict = Depends(require_admin),
) -> dict:
	"""Upload and index an admin knowledge document into the shared RAG store."""

	admin_id = current_user.get("id") or current_user.get("_id")
	return await upload_document(
		file=file,
		ticker=ticker,
		company=company,
		document_type=document_type,
		source="admin_doc",
		user_id=None,
		actor_user_id=str(admin_id) if admin_id is not None else None,
		job_id=job_id,
	)


@router.get("/admin/docs/{doc_id}/url")
async def get_admin_document_presigned_url(
	doc_id: str,
	page: int | None = Query(None, ge=1),
	download: bool = Query(False),
	current_user: dict = Depends(require_admin),
) -> dict:
	"""Issue a short-lived R2 presigned URL for an admin knowledge document or page image."""

	_ = current_user
	cleaned_doc_id = str(doc_id or "").strip()
	if not cleaned_doc_id:
		raise HTTPException(
			status_code=status.HTTP_400_BAD_REQUEST,
			detail="Document id is required",
		)

	doc_info = await asyncio.to_thread(
		rag_service.get_admin_document_storage_info,
		cleaned_doc_id,
		page=page,
	)
	if not doc_info:
		raise HTTPException(
			status_code=status.HTTP_404_NOT_FOUND,
			detail="Document not found",
		)

	object_key = doc_info.get("page_image_r2_key") if page is not None else doc_info.get("r2_key")
	if not object_key:
		raise HTTPException(
			status_code=status.HTTP_404_NOT_FOUND,
			detail="Stored document object not found",
		)

	storage = get_object_storage_service()
	try:
		url = await asyncio.to_thread(
			storage.generate_presigned_url,
			str(object_key),
			filename=doc_info.get("doc_name"),
			inline=not download,
		)
	except ObjectStorageNotConfiguredError as exc:
		raise HTTPException(
			status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
			detail="Object storage is not configured",
		) from exc
	except ObjectStorageError as exc:
		raise HTTPException(
			status_code=status.HTTP_502_BAD_GATEWAY,
			detail="Failed to generate document access URL",
		) from exc

	return {
		"doc_id": cleaned_doc_id,
		"page": page,
		"url": url,
		"expires_in": storage.settings.presigned_url_ttl_seconds,
	}


@router.delete("/admin/docs/{doc_id}")
async def delete_admin_document_route(
	doc_id: str,
	request: Request,
	current_user: dict = Depends(require_admin),
) -> dict:
	"""Delete an admin-indexed knowledge document and emit a structured audit log."""

	admin_id = current_user.get("id") or current_user.get("_id")
	cleaned_doc_id = str(doc_id or "").strip()
	if not cleaned_doc_id:
		raise HTTPException(
			status_code=status.HTTP_400_BAD_REQUEST,
			detail="Document id is required",
		)

	stored_keys = await asyncio.to_thread(
		rag_service.list_document_storage_keys,
		cleaned_doc_id,
		source="admin_doc",
	)
	doc_info = await asyncio.to_thread(
		rag_service.get_admin_document_storage_info,
		cleaned_doc_id,
	)
	if not doc_info and not stored_keys:
		emit_audit_event(
			"document.delete.denied",
			outcome="denied",
			actor_user_id=str(admin_id) if admin_id is not None else None,
			actor_role=normalize_role(current_user.get("role")),
			target_type="admin_doc",
			target_id=cleaned_doc_id,
			reason="not_found",
			request=request,
		)
		raise HTTPException(
			status_code=status.HTTP_404_NOT_FOUND,
			detail="Document not found",
		)

	storage = get_object_storage_service()
	if storage.is_configured:
		try:
			prefix = build_doc_prefix(source="admin_doc", doc_id=cleaned_doc_id)
			await asyncio.to_thread(storage.delete_prefix, prefix)
			for key in stored_keys:
				if not key.startswith(prefix):
					await asyncio.to_thread(storage.delete_object, key)
		except Exception as exc:
			logger.error(
				"Failed to delete R2 objects for admin doc_id=%s",
				cleaned_doc_id,
				exc_info=True,
			)
			raise HTTPException(
				status_code=status.HTTP_502_BAD_GATEWAY,
				detail="Failed to delete document from object storage",
			) from exc

	deleted_count = await asyncio.to_thread(
		rag_service.delete_admin_document,
		cleaned_doc_id,
	)
	if deleted_count == 0:
		raise HTTPException(
			status_code=status.HTTP_404_NOT_FOUND,
			detail="Document not found",
		)

	emit_audit_event(
		"document.delete.success",
		outcome="success",
		actor_user_id=str(admin_id) if admin_id is not None else None,
		actor_role=normalize_role(current_user.get("role")),
		target_type="admin_doc",
		target_id=cleaned_doc_id,
		request=request,
		metadata={"chunks_deleted": deleted_count},
	)
	return {
		"success": True,
		"doc_id": cleaned_doc_id,
		"chunks_deleted": deleted_count,
	}
