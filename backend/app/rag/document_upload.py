"""Shared multimodal document upload workflow for PortSense ingestion."""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from threading import Lock
import time
from typing import Any
from uuid import uuid4

from fastapi import HTTPException, UploadFile, status

from app.documents.pdf_parser import (
	PDFPageLimitExceededError,
	PDFParseError,
	iter_pdf_pages,
)
from app.infrastructure.object_storage import (
	build_doc_prefix,
	build_original_key,
	build_page_image_key,
	get_object_storage_service,
)
from app.infrastructure.observability.audit import emit_audit_event
from app.llm.providers.base import MultimodalEmbeddingInput
from app.rag import chunker, embeddings
from app.rag import vector_search as rag_service
from app.rag.ticker_utils import normalize_ticker

logger = logging.getLogger(__name__)

SUPPORTED_DOCUMENT_TYPES = {
	"annual_report",
	"quarterly_report",
	"earnings_call",
	"presentation",
	"faq",
	"policy",
}
SUPPORTED_FILE_TYPES = {".pdf", ".txt"}
MAX_UPLOAD_SIZE_BYTES = 20 * 1024 * 1024

_UPLOAD_JOB_TTL_SECONDS = 900.0
_upload_jobs_lock = Lock()
_upload_jobs: dict[tuple[str, str], dict[str, Any]] = {}


def set_upload_progress(
	job_id: str | None,
	*,
	actor_id: str | None,
	stage: str,
	label: str,
	progress: int,
	error: str | None = None,
	done: bool = False,
) -> None:
	"""Record upload pipeline stage progress for an optional client-supplied job_id."""
	cleaned_job_id = str(job_id or "").strip()
	if not cleaned_job_id:
		return
	actor_key = str(actor_id or "anonymous").strip() or "anonymous"
	now = time.monotonic()
	with _upload_jobs_lock:
		if len(_upload_jobs) > 200:
			expired = [
				k for k, v in _upload_jobs.items()
				if now - float(v.get("updated_at", 0.0)) > _UPLOAD_JOB_TTL_SECONDS
			]
			for k in expired:
				_upload_jobs.pop(k, None)
		_upload_jobs[(actor_key, cleaned_job_id)] = {
			"job_id": cleaned_job_id,
			"stage": stage,
			"label": label,
			"progress": max(0, min(100, int(progress))),
			"error": error,
			"done": done,
			"updated_at": now,
		}


def get_upload_progress(job_id: str, *, actor_id: str | None) -> dict[str, Any] | None:
	"""Return the latest upload stage progress for the given actor and job_id."""
	cleaned_job_id = str(job_id or "").strip()
	if not cleaned_job_id:
		return None
	actor_key = str(actor_id or "anonymous").strip() or "anonymous"
	with _upload_jobs_lock:
		entry = _upload_jobs.get((actor_key, cleaned_job_id))
		if entry is None:
			return None
		return {
			"job_id": entry["job_id"],
			"stage": entry["stage"],
			"label": entry["label"],
			"progress": entry["progress"],
			"error": entry["error"],
			"done": entry["done"],
		}


def _extract_txt_text(file_bytes: bytes) -> str:
	"""Decode a UTF-8 text document into a string."""

	try:
		return file_bytes.decode("utf-8").strip()
	except UnicodeDecodeError as exc:
		raise HTTPException(
			status_code=status.HTTP_400_BAD_REQUEST,
			detail="Text files must be UTF-8 encoded",
		) from exc


def _process_pdf_pages_and_upload_images(
	file_bytes: bytes,
	*,
	source: str,
	doc_id: str,
	user_id: str | None,
	storage: Any,
	store_in_r2: bool,
) -> tuple[list[dict[str, Any]], dict[int, bytes]]:
	"""Parse a PDF page-by-page with PyMuPDF and stream page PNGs to R2."""
	parsed_pages_meta: list[dict[str, Any]] = []
	page_images_by_page: dict[int, bytes] = {}

	for page in iter_pdf_pages(file_bytes):
		page_image_r2_key: str | None = None
		if page.image_bytes:
			page_images_by_page[page.page_number] = page.image_bytes
			if store_in_r2:
				page_image_r2_key = build_page_image_key(
					source=source,
					doc_id=doc_id,
					page_number=page.page_number,
					user_id=user_id,
				)
				storage.put_bytes(
					page_image_r2_key,
					page.image_bytes,
					content_type="image/png",
					metadata={"doc_id": doc_id, "page": str(page.page_number)},
				)

		parsed_pages_meta.append(
			{
				"page_number": page.page_number,
				"text": page.text,
				"has_images": page.has_images,
				"is_scanned": page.is_scanned,
				"page_image_r2_key": page_image_r2_key,
			}
		)

	return parsed_pages_meta, page_images_by_page


def _cleanup_r2_doc(
	*,
	storage: Any,
	source: str,
	doc_id: str,
	user_id: str | None,
) -> None:
	"""Best-effort cleanup of R2 objects when downstream ingestion fails."""
	try:
		prefix = build_doc_prefix(source=source, doc_id=doc_id, user_id=user_id)
		storage.delete_prefix(prefix)
	except Exception:
		logger.warning("Failed to clean up R2 objects for doc_id=%s", doc_id, exc_info=True)


async def upload_document(
	file: UploadFile,
	ticker: str | None = None,
	company: str | None = None,
	document_type: str = "faq",
	source: str = "user_doc",
	user_id: str | None = None,
	actor_user_id: str | None = None,
	job_id: str | None = None,
) -> dict:
	"""Validate, store in R2, parse page-by-page, chunk, embed, index, and audit."""

	audit_actor = actor_user_id or user_id
	set_upload_progress(
		job_id,
		actor_id=audit_actor,
		stage="validating",
		label="Validating document...",
		progress=10,
	)
	normalized_ticker = normalize_ticker(ticker) or None
	normalized_company = str(company).strip() or None if company is not None else None
	if source != "user_doc" and not normalized_ticker:
		emit_audit_event(
			"document.upload.rejected",
			outcome="rejected",
			actor_user_id=audit_actor,
			target_type=source,
			reason="missing_ticker",
		)
		raise HTTPException(
			status_code=status.HTTP_400_BAD_REQUEST,
			detail="Ticker is required",
		)

	effective_user_id = user_id
	if source == "user_doc":
		normalized_user_id = str(user_id).strip() if user_id is not None else ""
		if not normalized_user_id:
			emit_audit_event(
				"document.upload.rejected",
				outcome="rejected",
				actor_user_id=audit_actor,
				target_type=source,
				reason="missing_user_id",
			)
			raise HTTPException(
				status_code=status.HTTP_400_BAD_REQUEST,
				detail="user_id is required for user_doc uploads",
			)
		effective_user_id = normalized_user_id
		audit_actor = actor_user_id or effective_user_id

	if document_type not in SUPPORTED_DOCUMENT_TYPES:
		emit_audit_event(
			"document.upload.rejected",
			outcome="rejected",
			actor_user_id=audit_actor,
			target_type=source,
			reason="unsupported_document_type",
		)
		raise HTTPException(
			status_code=status.HTTP_400_BAD_REQUEST,
			detail="Unsupported document type",
		)

	file_name = file.filename or ""
	file_extension = Path(file_name).suffix.lower()
	if file_extension not in SUPPORTED_FILE_TYPES:
		emit_audit_event(
			"document.upload.rejected",
			outcome="rejected",
			actor_user_id=audit_actor,
			target_type=source,
			reason="unsupported_file_type",
		)
		raise HTTPException(
			status_code=status.HTTP_400_BAD_REQUEST,
			detail="Unsupported file type",
		)

	file_bytes = await file.read()
	if len(file_bytes) > MAX_UPLOAD_SIZE_BYTES:
		emit_audit_event(
			"document.upload.rejected",
			outcome="rejected",
			actor_user_id=audit_actor,
			target_type=source,
			reason="file_too_large",
			metadata={"size_bytes": len(file_bytes)},
		)
		raise HTTPException(
			status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
			detail="File larger than 20 MB",
		)

	doc_id = str(uuid4())
	storage = get_object_storage_service()
	store_in_r2 = bool(storage.is_configured)
	r2_key: str | None = None
	pages_processed = 0
	page_images_by_page: dict[int, bytes] = {}

	if file_extension == ".pdf":
		set_upload_progress(
			job_id,
			actor_id=audit_actor,
			stage="parsing",
			label="Parsing PDF pages & extracting images...",
			progress=30,
		)
		try:
			parsed_pages_meta, page_images_by_page = await asyncio.to_thread(
				_process_pdf_pages_and_upload_images,
				file_bytes,
				source=source,
				doc_id=doc_id,
				user_id=effective_user_id,
				storage=storage,
				store_in_r2=store_in_r2,
			)
		except PDFPageLimitExceededError as exc:
			set_upload_progress(
				job_id,
				actor_id=audit_actor,
				stage="failed",
				label="PDF page limit exceeded",
				progress=100,
				error=str(exc),
				done=True,
			)
			emit_audit_event(
				"document.upload.rejected",
				outcome="rejected",
				actor_user_id=audit_actor,
				target_type=source,
				target_id=doc_id,
				reason="too_many_pages",
				metadata={"page_count": exc.page_count, "max_pages": exc.max_pages},
			)
			raise HTTPException(
				status_code=status.HTTP_400_BAD_REQUEST,
				detail=str(exc),
			) from exc
		except PDFParseError as exc:
			set_upload_progress(
				job_id,
				actor_id=audit_actor,
				stage="failed",
				label="Invalid or unreadable PDF file",
				progress=100,
				error="Invalid or unreadable PDF file",
				done=True,
			)
			emit_audit_event(
				"document.upload.rejected",
				outcome="rejected",
				actor_user_id=audit_actor,
				target_type=source,
				target_id=doc_id,
				reason="pdf_parse_failed",
			)
			raise HTTPException(
				status_code=status.HTTP_400_BAD_REQUEST,
				detail="Invalid or unreadable PDF file",
			) from exc

		pages_processed = len(parsed_pages_meta)
		if store_in_r2:
			set_upload_progress(
				job_id,
				actor_id=audit_actor,
				stage="uploading_storage",
				label="Uploading document to Cloudflare R2...",
				progress=48,
			)
			r2_key = build_original_key(
				source=source,
				doc_id=doc_id,
				extension=file_extension,
				user_id=effective_user_id,
			)
			await asyncio.to_thread(
				storage.put_bytes,
				r2_key,
				file_bytes,
				content_type="application/pdf",
				metadata={"doc_id": doc_id, "document_type": document_type},
			)

		set_upload_progress(
			job_id,
			actor_id=audit_actor,
			stage="chunking",
			label=f"Chunking {pages_processed} page(s) into segments...",
			progress=62,
		)
		chunks = chunker.chunk_pages(
			parsed_pages_meta,
			doc_id=doc_id,
			ticker=normalized_ticker,
			company=normalized_company,
			doc_name=file_name,
			document_type=document_type,
			source=source,
			user_id=effective_user_id,
			r2_key=r2_key,
		)
	else:
		set_upload_progress(
			job_id,
			actor_id=audit_actor,
			stage="parsing",
			label="Parsing text document...",
			progress=30,
		)
		text = _extract_txt_text(file_bytes)
		if not text.strip():
			set_upload_progress(
				job_id,
				actor_id=audit_actor,
				stage="failed",
				label="Extracted document text is empty",
				progress=100,
				error="Extracted document text is empty",
				done=True,
			)
			emit_audit_event(
				"document.upload.rejected",
				outcome="rejected",
				actor_user_id=audit_actor,
				target_type=source,
				target_id=doc_id,
				reason="empty_document_text",
			)
			raise HTTPException(
				status_code=status.HTTP_400_BAD_REQUEST,
				detail="Extracted document text is empty",
			)
		if store_in_r2:
			set_upload_progress(
				job_id,
				actor_id=audit_actor,
				stage="uploading_storage",
				label="Uploading document to Cloudflare R2...",
				progress=48,
			)
			r2_key = build_original_key(
				source=source,
				doc_id=doc_id,
				extension=file_extension,
				user_id=effective_user_id,
			)
			await asyncio.to_thread(
				storage.put_bytes,
				r2_key,
				file_bytes,
				content_type="text/plain; charset=utf-8",
				metadata={"doc_id": doc_id, "document_type": document_type},
			)
		set_upload_progress(
			job_id,
			actor_id=audit_actor,
			stage="chunking",
			label="Chunking document into segments...",
			progress=62,
		)
		chunks = chunker.chunk_text(
			text=text,
			doc_id=doc_id,
			ticker=normalized_ticker,
			company=normalized_company,
			doc_name=file_name,
			document_type=document_type,
			source=source,
			user_id=effective_user_id,
			r2_key=r2_key,
		)

	if not chunks:
		if store_in_r2:
			await asyncio.to_thread(
				_cleanup_r2_doc,
				storage=storage,
				source=source,
				doc_id=doc_id,
				user_id=effective_user_id,
			)
		emit_audit_event(
			"document.upload.rejected",
			outcome="rejected",
			actor_user_id=audit_actor,
			target_type=source,
			target_id=doc_id,
			reason="empty_document_text",
		)
		raise HTTPException(
			status_code=status.HTTP_400_BAD_REQUEST,
			detail="Extracted document text is empty",
		)

	set_upload_progress(
		job_id,
		actor_id=audit_actor,
		stage="embedding",
		label=f"Generating embeddings for {len(chunks)} chunk(s)...",
		progress=80,
	)
	try:
		if page_images_by_page:
			attached_pages: set[int] = set()
			multimodal_inputs: list[MultimodalEmbeddingInput] = []
			for chunk in chunks:
				page_num = chunk.get("page")
				image_bytes = None
				if isinstance(page_num, int) and page_num in page_images_by_page and page_num not in attached_pages:
					image_bytes = page_images_by_page[page_num]
					attached_pages.add(page_num)
				multimodal_inputs.append(
					MultimodalEmbeddingInput(
						text=chunk["text"],
						image_bytes=image_bytes,
						mime_type="image/png",
					)
				)
			embedding_vectors = await asyncio.to_thread(
				embeddings.embed_multimodal_chunks,
				multimodal_inputs,
			)
		else:
			embedding_vectors = await asyncio.to_thread(
				embeddings.embed_texts,
				[chunk["text"] for chunk in chunks],
			)
	except HTTPException:
		if store_in_r2:
			await asyncio.to_thread(
				_cleanup_r2_doc,
				storage=storage,
				source=source,
				doc_id=doc_id,
				user_id=effective_user_id,
			)
		raise
	except Exception as exc:  # pragma: no cover - service exceptions are surfaced as HTTP errors
		if store_in_r2:
			await asyncio.to_thread(
				_cleanup_r2_doc,
				storage=storage,
				source=source,
				doc_id=doc_id,
				user_id=effective_user_id,
			)
		emit_audit_event(
			"document.upload.failed",
			outcome="failure",
			actor_user_id=audit_actor,
			target_type=source,
			target_id=doc_id,
			reason="embedding_generation_failed",
		)
		raise HTTPException(
			status_code=status.HTTP_502_BAD_GATEWAY,
			detail="Embedding generation failed",
		) from exc

	set_upload_progress(
		job_id,
		actor_id=audit_actor,
		stage="indexing",
		label=f"Indexing {len(chunks)} chunk(s) in vector store...",
		progress=92,
	)
	try:
		await asyncio.to_thread(rag_service.store_doc_chunks, chunks, embedding_vectors)
	except HTTPException:
		if store_in_r2:
			await asyncio.to_thread(
				_cleanup_r2_doc,
				storage=storage,
				source=source,
				doc_id=doc_id,
				user_id=effective_user_id,
			)
		raise
	except Exception as exc:  # pragma: no cover - storage exceptions are surfaced as HTTP errors
		if store_in_r2:
			await asyncio.to_thread(
				_cleanup_r2_doc,
				storage=storage,
				source=source,
				doc_id=doc_id,
				user_id=effective_user_id,
			)
		set_upload_progress(
			job_id,
			actor_id=audit_actor,
			stage="failed",
			label="Failed to store document chunks",
			progress=100,
			error="Failed to store document chunks",
			done=True,
		)
		emit_audit_event(
			"document.upload.failed",
			outcome="failure",
			actor_user_id=audit_actor,
			target_type=source,
			target_id=doc_id,
			reason="storage_failed",
		)
		raise HTTPException(
			status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
			detail="Failed to store document chunks",
		) from exc

	set_upload_progress(
		job_id,
		actor_id=audit_actor,
		stage="completed",
		label="Document indexed successfully",
		progress=100,
		done=True,
	)
	emit_audit_event(
		"document.upload.success",
		outcome="success",
		actor_user_id=audit_actor,
		target_type=source,
		target_id=doc_id,
		metadata={
			"document_type": document_type,
			"ticker": normalized_ticker,
			"chunks_stored": len(chunks),
			"size_bytes": len(file_bytes),
			"pages_processed": pages_processed,
			"page_images_stored": len(page_images_by_page),
			"r2_stored": bool(r2_key),
		},
	)

	return {
		"success": True,
		"message": "Document indexed successfully.",
		"doc_id": doc_id,
		"ticker": normalized_ticker,
		"company": normalized_company,
		"document_type": document_type,
		"chunks_stored": len(chunks),
		"pages_processed": pages_processed,
		"page_images_stored": len(page_images_by_page),
		"r2_key": r2_key,
	}
