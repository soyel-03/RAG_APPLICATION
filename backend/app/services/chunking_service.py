import re
from dataclasses import dataclass
from typing import List, Optional

from app.services.document_processor import ExtractedPage


@dataclass
class TextChunk:
    chunk_id: str
    document_id: str
    filename: str
    text: str
    chunk_index: int
    page_number: Optional[int] = None


def _split_into_units(text: str) -> List[str]:
    """Split text into paragraphs, and split oversized paragraphs into sentences."""
    paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
    units: List[str] = []
    for para in paragraphs:
        if len(para) <= 600:
            units.append(para)
        else:
            sentences = re.split(r"(?<=[.!?])\s+", para)
            units.extend(s.strip() for s in sentences if s.strip())
    return units


def chunk_pages(
    pages: List[ExtractedPage],
    document_id: str,
    filename: str,
    chunk_size: int = 1000,
    chunk_overlap: int = 200,
) -> List[TextChunk]:
    """
    Chunk extracted pages into overlapping passages, preferring paragraph and sentence boundaries.
    """
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive")
    if chunk_overlap >= chunk_size:
        chunk_overlap = max(0, chunk_size // 4)

    chunks: List[TextChunk] = []
    chunk_index = 0

    for page in pages:
        units = _split_into_units(page.text)
        current = ""

        for unit in units:
            # If a single unit exceeds chunk_size, slice it cleanly
            if len(unit) > chunk_size:
                if current:
                    chunks.append(
                        TextChunk(
                            chunk_id=f"{document_id}_chunk_{chunk_index}",
                            document_id=document_id,
                            filename=filename,
                            text=current.strip(),
                            chunk_index=chunk_index,
                            page_number=page.page_number,
                        )
                    )
                    chunk_index += 1
                    current = ""

                start = 0
                while start < len(unit):
                    end = start + chunk_size
                    part = unit[start:end].strip()
                    if part:
                        chunks.append(
                            TextChunk(
                                chunk_id=f"{document_id}_chunk_{chunk_index}",
                                document_id=document_id,
                                filename=filename,
                                text=part,
                                chunk_index=chunk_index,
                                page_number=page.page_number,
                            )
                        )
                        chunk_index += 1
                    start += max(1, chunk_size - chunk_overlap)
                continue

            candidate = f"{current}\n\n{unit}".strip() if current else unit
            if len(candidate) <= chunk_size:
                current = candidate
            else:
                if current:
                    chunks.append(
                        TextChunk(
                            chunk_id=f"{document_id}_chunk_{chunk_index}",
                            document_id=document_id,
                            filename=filename,
                            text=current.strip(),
                            chunk_index=chunk_index,
                            page_number=page.page_number,
                        )
                    )
                    chunk_index += 1

                # Carry overlap from the end of the previous chunk
                if chunk_overlap > 0 and current:
                    overlap_text = current[-chunk_overlap:].strip()
                    current = f"{overlap_text}\n\n{unit}".strip()
                    if len(current) > chunk_size:
                        current = unit
                else:
                    current = unit

        if current.strip():
            chunks.append(
                TextChunk(
                    chunk_id=f"{document_id}_chunk_{chunk_index}",
                    document_id=document_id,
                    filename=filename,
                    text=current.strip(),
                    chunk_index=chunk_index,
                    page_number=page.page_number,
                )
            )
            chunk_index += 1

    return chunks
