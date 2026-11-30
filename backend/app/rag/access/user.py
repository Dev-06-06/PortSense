"""Authenticated user RAG ingestion, inventory, deletion, and Q&A router.

This router allows any authenticated user to upload, list, delete, and query
personal knowledge documents that are isolated per user during retrieval.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile, status
from pydantic import BaseModel, ConfigDict, Field

from app.auth.verify_token import get_current_user
from app.gemini.gemini_services import get_user_doc_answer
from app.infrastructure.object_storage import (
	ObjectStorageError,
	ObjectStorageNotConfiguredError,
	build_doc_prefix,
	get_object_storage_service,
)
from app.infrastructure.observability.audit import emit_audit_event
from app.rag import embeddings
from app.rag import vector_search as rag_service
from app.rag.document_upload import get_upload_progress, upload_document
from app.rag.ticker_utils import normalize_ticker


router = APIRouter(tags=["user-rag"])
logger = logging.getLogger(__name__)


class AskAiRequest(BaseModel):
	"""Validated question payload scoped to the authenticated user's uploaded docs."""

	model_config = ConfigDict(extra="forbid")

	question: str = Field(min_length=1)
	ticker: str | None = None


class AskAiResponse(BaseModel):
	"""Response returned from user-scoped document Q&A."""

	answer: str
	sources: list[dict]
	chunks_used: int


def _get_user_id(current_user: dict) -> str:
	"""Return the authenticated user's id as a string."""

	user_id = current_user.get("id") or current_user.get("_id")
	if user_id is None:
		raise HTTPException(
			status_code=status.HTTP_401_UNAUTHORIZED,
			detail="Missing or invalid token",
		)
	return str(user_id)


def _normalize_ticker(ticker: str | None) -> str | None:
	"""Normalize an optional ticker filter."""

	normalized_ticker = normalize_ticker(ticker)
	return normalized_ticker or None


@router.post("/user/upload-doc")
async def upload_user_document(
	file: UploadFile = File(...),
	ticker: str | None = Form(None),
	company: str | None = Form(None),
	document_type: Literal[
		"annual_report",
		"quarterly_report",
		"earnings_call",
		"presentation",
		"faq",
		"policy",
	] = Form("faq"),
	job_id: str | None = Form(None),
	current_user: dict = Depends(get_current_user),
) -> dict:
	"""Upload and index a user-owned knowledge document into the shared RAG store."""

	user_id = _get_user_id(current_user)
	result = await upload_document(
		file=file,
		ticker=ticker,
		company=company,
		document_type=document_type,
		source="user_doc",
		user_id=user_id,
		job_id=job_id,
	)

	return {
		"success": bool(result.get("success", True)),
		"doc_id": result.get("doc_id"),
		"ticker": result.get("ticker"),
		"company": result.get("company"),
		"document_type": result.get("document_type", document_type),
		"chunks_stored": int(result.get("chunks_stored", 0)),
		"pages_processed": int(result.get("pages_processed", 0)),
		"page_images_stored": int(result.get("page_images_stored", 0)),
		"r2_stored": bool(result.get("r2_key")),
	}


@router.get("/user/upload-status/{job_id}")
async def get_user_upload_status(
	job_id: str,
	current_user: dict = Depends(get_current_user),
) -> dict:
	"""Return current pipeline stage progress for an in-flight or recent document upload."""
	user_id = _get_user_id(current_user)
	progress = get_upload_progress(job_id, actor_id=user_id)
	if progress is None:
		raise HTTPException(
			status_code=status.HTTP_404_NOT_FOUND,
			detail="Upload job not found",
		)
	return progress


@router.get("/user/docs")
async def list_user_documents(
	current_user: dict = Depends(get_current_user),
) -> dict:
	"""List uploaded personal document metadata belonging strictly to the current user."""

	user_id = _get_user_id(current_user)
	docs = await asyncio.to_thread(rag_service.list_user_document_inventory, user_id, limit=50)
	return {"documents": docs}


@router.get("/user/docs/{doc_id}/url")
async def get_user_document_presigned_url(
	doc_id: str,
	request: Request,
	page: int | None = Query(None, ge=1),
	download: bool = Query(False),
	current_user: dict = Depends(get_current_user),
) -> dict:
	"""Issue a short-lived R2 presigned URL for an owned document or page image."""

	user_id = _get_user_id(current_user)
	cleaned_doc_id = str(doc_id or "").strip()
	if not cleaned_doc_id:
		raise HTTPException(
			status_code=status.HTTP_400_BAD_REQUEST,
			detail="Document id is required",
		)

	doc_info = await asyncio.to_thread(
		rag_service.get_user_document_storage_info,
		cleaned_doc_id,
		user_id,
		page=page,
	)
	if not doc_info:
		emit_audit_event(
			"document.access.denied",
			outcome="denied",
			actor_user_id=user_id,
			target_type="user_doc",
			target_id=cleaned_doc_id,
			reason="not_found_or_not_owned",
			request=request,
		)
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


@router.delete("/user/docs/{doc_id}")
async def delete_user_document_route(
	doc_id: str,
	request: Request,
	current_user: dict = Depends(get_current_user),
) -> dict:
	"""Delete one personal document owned by the authenticated user and audit the action."""

	user_id = _get_user_id(current_user)
	cleaned_doc_id = str(doc_id or "").strip()
	if not cleaned_doc_id:
		raise HTTPException(
			status_code=status.HTTP_400_BAD_REQUEST,
			detail="Document id is required",
		)

	stored_keys = await asyncio.to_thread(
		rag_service.list_document_storage_keys,
		cleaned_doc_id,
		source="user_doc",
		user_id=user_id,
	)
	doc_info = await asyncio.to_thread(
		rag_service.get_user_document_storage_info,
		cleaned_doc_id,
		user_id,
	)
	if not doc_info and not stored_keys:
		emit_audit_event(
			"document.delete.denied",
			outcome="denied",
			actor_user_id=user_id,
			target_type="user_doc",
			target_id=cleaned_doc_id,
			reason="not_found_or_not_owned",
			request=request,
		)
		raise HTTPException(
			status_code=status.HTTP_404_NOT_FOUND,
			detail="Document not found",
		)

	storage = get_object_storage_service()
	if storage.is_configured:
		try:
			prefix = build_doc_prefix(source="user_doc", doc_id=cleaned_doc_id, user_id=user_id)
			await asyncio.to_thread(storage.delete_prefix, prefix)
			for key in stored_keys:
				if not key.startswith(prefix):
					await asyncio.to_thread(storage.delete_object, key)
		except Exception as exc:
			logger.error(
				"Failed to delete R2 objects for user doc_id=%s user_id=%s",
				cleaned_doc_id,
				user_id,
				exc_info=True,
			)
			raise HTTPException(
				status_code=status.HTTP_502_BAD_GATEWAY,
				detail="Failed to delete document from object storage",
			) from exc

	deleted_count = await asyncio.to_thread(
		rag_service.delete_user_document,
		cleaned_doc_id,
		user_id,
	)
	if deleted_count == 0:
		raise HTTPException(
			status_code=status.HTTP_404_NOT_FOUND,
			detail="Document not found",
		)

	emit_audit_event(
		"document.delete.success",
		outcome="success",
		actor_user_id=user_id,
		target_type="user_doc",
		target_id=cleaned_doc_id,
		request=request,
		metadata={"chunks_deleted": deleted_count},
	)
	return {
		"success": True,
		"doc_id": cleaned_doc_id,
		"chunks_deleted": deleted_count,
	}


@router.post("/user/ask-ai", response_model=AskAiResponse)
async def ask_user_documents(
	payload: AskAiRequest,
	current_user: dict = Depends(get_current_user),
) -> dict:
	"""Retrieve the authenticated user's document chunks for a question."""

	user_id = _get_user_id(current_user)
	question = payload.question.strip()
	if not question:
		raise HTTPException(
			status_code=status.HTTP_400_BAD_REQUEST,
			detail="Question cannot be empty",
		)

	query_ticker = _normalize_ticker(payload.ticker)

	try:
		query_embedding = await asyncio.to_thread(embeddings.embed_query, question)
		retrieved_chunks = await asyncio.to_thread(
			rag_service.retrieve_user_doc_context,
			query_embedding,
			user_id,
			[query_ticker] if query_ticker else None,
		)
	except HTTPException:
		raise
	except Exception as exc:  # pragma: no cover - surfaced as API error in production
		raise HTTPException(
			status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
			detail="Failed to retrieve user document context",
		) from exc

	if not retrieved_chunks:
		return {
			"answer": "The uploaded documents do not contain enough information to answer this question.",
			"sources": [],
			"chunks_used": 0,
		}

	answer = await asyncio.to_thread(get_user_doc_answer, question, retrieved_chunks)

	sources = [
		{
			"ticker": chunk.get("ticker"),
			"company": chunk.get("company"),
			"doc_name": chunk.get("doc_name"),
			"document_type": chunk.get("document_type"),
			"chunk_index": chunk.get("chunk_index"),
			"score": chunk.get("score"),
		}
		for chunk in retrieved_chunks
	]

	return {
		"answer": answer,
		"sources": sources,
		"chunks_used": len(retrieved_chunks),
	}
