"""Render-safe, page-by-page PyMuPDF (fitz) parser for PortSense PDF ingestion."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass

from app.core.config import DEFAULT_PDF_MAX_PAGES, DEFAULT_PDF_MAX_RENDER_DPI


class PDFParseError(ValueError):
    """Raised when an uploaded PDF cannot be opened or decoded."""


class PDFPageLimitExceededError(PDFParseError):
    """Raised when an uploaded PDF exceeds the maximum allowed page count."""

    def __init__(self, page_count: int, max_pages: int) -> None:
        super().__init__(f"PDF has {page_count} pages, exceeding the limit of {max_pages} pages")
        self.page_count = page_count
        self.max_pages = max_pages


@dataclass(frozen=True)
class ParsedPage:
    """Single parsed PDF page with optional 150-DPI rendered PNG bytes."""

    page_number: int
    text: str
    has_images: bool
    is_scanned: bool
    image_bytes: bytes | None = None


def _extract_tables_text(page: object) -> str:
    """Extract structured table rows from a PyMuPDF page when available."""
    find_tables = getattr(page, "find_tables", None)
    if not callable(find_tables):
        return ""
    try:
        finder = find_tables()
    except Exception:
        return ""
    tables = getattr(finder, "tables", None) or []
    rendered_tables: list[str] = []
    for table in tables:
        try:
            rows = table.extract() or []
        except Exception:
            continue
        formatted_rows = [
            " | ".join(str(cell or "").replace("\n", " ").strip() for cell in row)
            for row in rows
            if any(str(cell or "").strip() for cell in row)
        ]
        if formatted_rows:
            rendered_tables.append("\n".join(formatted_rows))
    return "\n\n".join(rendered_tables).strip()


def iter_pdf_pages(
    file_bytes: bytes,
    *,
    max_pages: int = DEFAULT_PDF_MAX_PAGES,
    max_dpi: int = DEFAULT_PDF_MAX_RENDER_DPI,
    render_images: bool = True,
) -> Iterator[ParsedPage]:
    """Yield ParsedPage objects one page at a time without loading all pages into RAM."""
    if not file_bytes:
        raise PDFParseError("PDF file is empty")

    import pymupdf

    try:
        doc = pymupdf.open(stream=file_bytes, filetype="pdf")
    except Exception as exc:
        raise PDFParseError(f"Unable to open PDF document: {type(exc).__name__}") from exc

    try:
        page_count = len(doc)
        if page_count > max_pages:
            raise PDFPageLimitExceededError(page_count=page_count, max_pages=max_pages)

        effective_dpi = min(max(int(max_dpi), 72), DEFAULT_PDF_MAX_RENDER_DPI)
        for page_idx in range(page_count):
            page = doc.load_page(page_idx)
            raw_text = (page.get_text("text") or "").strip()
            tables_text = _extract_tables_text(page)
            if tables_text and not raw_text:
                combined_text = tables_text
            elif tables_text and tables_text not in raw_text:
                combined_text = f"{raw_text}\n\n[Table]\n{tables_text}".strip()
            else:
                combined_text = raw_text

            has_images = bool(page.get_images(full=False))
            is_scanned = len(combined_text.strip()) < 40
            image_bytes: bytes | None = None
            if render_images and (has_images or is_scanned):
                pixmap = page.get_pixmap(dpi=effective_dpi, alpha=False)
                try:
                    image_bytes = pixmap.tobytes("png")
                finally:
                    del pixmap

            yield ParsedPage(
                page_number=page_idx + 1,
                text=combined_text,
                has_images=has_images,
                is_scanned=is_scanned,
                image_bytes=image_bytes,
            )
    finally:
        doc.close()
