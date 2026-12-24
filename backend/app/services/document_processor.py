import re
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

import fitz  # PyMuPDF
from docx import Document as DocxDocument

from app.services.ocr_service import extract_text_from_image_bytes
from app.utils.logging import get_logger

logger = get_logger(__name__)


@dataclass
class ExtractedPage:
    text: str
    page_number: Optional[int] = None


def clean_text(text: str) -> str:
    """Normalize whitespace while preserving paragraph breaks."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def extract_document_pages(file_path: str, file_type: str) -> List[ExtractedPage]:
    """
    Extract text from PDF, DOCX, TXT, MD, or image files.
    Uses PyMuPDF for PDFs with automatic OCR fallback on sparse/scanned pages.
    """
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"File not found: {file_path}")

    ftype = file_type.lower().lstrip(".")

    if ftype == "pdf":
        return _extract_pdf(path)
    if ftype == "docx":
        return _extract_docx(path)
    if ftype in {"txt", "md"}:
        return _extract_text_file(path)
    if ftype in {"png", "jpg", "jpeg"}:
        raw = path.read_bytes()
        text = clean_text(extract_text_from_image_bytes(raw))
        if not text:
            raise ValueError("No readable text could be extracted from the image via OCR.")
        return [ExtractedPage(text=text, page_number=1)]

    raise ValueError(f"Unsupported file type: {file_type}")


def _extract_pdf(path: Path) -> List[ExtractedPage]:
    pages: List[ExtractedPage] = []
    doc = fitz.open(str(path))
    try:
        for idx, page in enumerate(doc, start=1):
            text = clean_text(page.get_text("text") or "")
            if len(text) < 30:
                # Sparse or scanned page -> attempt OCR
                try:
                    pix = page.get_pixmap(dpi=200)
                    img_bytes = pix.tobytes("png")
                    ocr_text = clean_text(extract_text_from_image_bytes(img_bytes))
                    if len(ocr_text) > len(text):
                        text = ocr_text
                except RuntimeError as exc:
                    logger.warning("OCR fallback skipped on page %d: %s", idx, exc)
            if text:
                pages.append(ExtractedPage(text=text, page_number=idx))
    finally:
        doc.close()

    if not pages:
        raise ValueError("No extractable text found in PDF.")
    return pages


def _extract_docx(path: Path) -> List[ExtractedPage]:
    doc = DocxDocument(str(path))
    paragraphs = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
    for table in doc.tables:
        for row in table.rows:
            row_text = " | ".join(cell.text.strip() for cell in row.cells if cell.text.strip())
            if row_text:
                paragraphs.append(row_text)
    full_text = clean_text("\n\n".join(paragraphs))
    if not full_text:
        raise ValueError("DOCX document contains no readable text.")
    return [ExtractedPage(text=full_text, page_number=None)]


def _extract_text_file(path: Path) -> List[ExtractedPage]:
    raw = path.read_bytes()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        text = raw.decode("latin-1")
    cleaned = clean_text(text)
    if not cleaned:
        raise ValueError("Text document is empty.")
    return [ExtractedPage(text=cleaned, page_number=None)]
