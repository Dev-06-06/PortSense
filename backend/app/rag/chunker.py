"""Structure-aware text chunking helpers using langchain-text-splitters.

This module splits extracted document text or page streams into overlapping
chunks and attaches provenance metadata (doc_id, user_id, page, chunk_index,
r2_key, page_image_r2_key). It intentionally does not perform embedding or
MongoDB operations.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime, timezone
from typing import Any

from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.rag.ticker_utils import normalize_ticker


CHUNK_SIZE = 500
OVERLAP = 50
_SEPARATORS = ["\n\n", "\n", ". ", " ", ""]


def _word_length(text: str) -> int:
	return len(text.split())


def _build_splitter(
	*,
	chunk_size: int = CHUNK_SIZE,
	chunk_overlap: int = OVERLAP,
) -> RecursiveCharacterTextSplitter:
	return RecursiveCharacterTextSplitter(
		chunk_size=chunk_size,
		chunk_overlap=chunk_overlap,
		length_function=_word_length,
		separators=_SEPARATORS,
		keep_separator=False,
	)


def _detect_section_heading(text: str) -> str | None:
	"""Best-effort extraction of a short leading heading from a page or chunk."""
	for line in text.splitlines():
		cleaned = line.strip()
		if not cleaned:
			continue
		if len(cleaned) <= 100 and not cleaned.endswith(".") and len(cleaned.split()) <= 12:
			return cleaned
		break
	return None


def chunk_text(
	text: str,
	doc_id: str,
	ticker: str | None,
	company: str | None,
	doc_name: str,
	document_type: str,
	source: str,
	user_id: str | None = None,
	*,
	r2_key: str | None = None,
	page: int | None = None,
	page_image_r2_key: str | None = None,
) -> list[dict]:
	"""Split text into overlapping structure-aware chunks with provenance metadata."""

	if not text or not text.strip():
		raise ValueError("text cannot be empty or whitespace only")

	splitter = _build_splitter()
	chunk_texts = [c.strip() for c in splitter.split_text(text.strip()) if c and c.strip()]
	if not chunk_texts:
		chunk_texts = [text.strip()]

	total_chunks = len(chunk_texts)
	created_at = datetime.now(timezone.utc)
	normalized_ticker = normalize_ticker(ticker) or None
	normalized_company = str(company).strip() or None if company is not None else None
	normalized_user_id = str(user_id).strip() if user_id is not None else None
	uploaded_by = "admin" if source == "admin_doc" else normalized_user_id

	chunks: list[dict] = []
	for chunk_index, chunk in enumerate(chunk_texts):
		item: dict[str, Any] = {
			"text": chunk,
			"doc_id": doc_id,
			"doc_name": doc_name,
			"document_type": document_type,
			"ticker": normalized_ticker,
			"company": normalized_company,
			"source": source,
			"user_id": normalized_user_id,
			"chunk_index": chunk_index,
			"total_chunks": total_chunks,
			"created_at": created_at,
			"uploaded_by": uploaded_by,
		}
		if r2_key:
			item["r2_key"] = r2_key
		if page is not None:
			item["page"] = int(page)
		if page_image_r2_key:
			item["page_image_r2_key"] = page_image_r2_key
		section = _detect_section_heading(chunk)
		if section:
			item["section"] = section
		chunks.append(item)

	return chunks


def chunk_pages(
	pages: Iterable[dict[str, Any]],
	*,
	doc_id: str,
	ticker: str | None,
	company: str | None,
	doc_name: str,
	document_type: str,
	source: str,
	user_id: str | None = None,
	r2_key: str | None = None,
) -> list[dict]:
	"""Chunk an iterable of parsed pages while preserving page, section, and R2 provenance."""

	splitter = _build_splitter()
	created_at = datetime.now(timezone.utc)
	normalized_ticker = normalize_ticker(ticker) or None
	normalized_company = str(company).strip() or None if company is not None else None
	normalized_user_id = str(user_id).strip() if user_id is not None else None
	uploaded_by = "admin" if source == "admin_doc" else normalized_user_id

	raw_chunks: list[dict[str, Any]] = []
	for page_entry in pages:
		page_number = int(page_entry["page_number"])
		page_text = str(page_entry.get("text") or "").strip()
		page_image_r2_key = page_entry.get("page_image_r2_key")
		has_images = bool(page_entry.get("has_images", False))
		is_scanned = bool(page_entry.get("is_scanned", False))

		if not page_text:
			if page_image_r2_key:
				page_text = f"[Visual/scanned content on page {page_number} of {doc_name}]"
			else:
				continue

		page_section = _detect_section_heading(page_text)
		split_pieces = [c.strip() for c in splitter.split_text(page_text) if c and c.strip()]
		if not split_pieces:
			split_pieces = [page_text]

		for piece in split_pieces:
			item: dict[str, Any] = {
				"text": piece,
				"doc_id": doc_id,
				"doc_name": doc_name,
				"document_type": document_type,
				"ticker": normalized_ticker,
				"company": normalized_company,
				"source": source,
				"user_id": normalized_user_id,
				"page": page_number,
				"created_at": created_at,
				"uploaded_by": uploaded_by,
				"has_images": has_images,
				"is_scanned": is_scanned,
			}
			if r2_key:
				item["r2_key"] = r2_key
			if page_image_r2_key:
				item["page_image_r2_key"] = page_image_r2_key
			if page_section:
				item["section"] = page_section
			raw_chunks.append(item)

	total_chunks = len(raw_chunks)
	for idx, item in enumerate(raw_chunks):
		item["chunk_index"] = idx
		item["total_chunks"] = total_chunks

	return raw_chunks
