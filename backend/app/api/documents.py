from pathlib import Path
from typing import List
import uuid

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database.connection import get_db
from app.database.repository import DocumentRepository
from app.schemas.document import DocumentOut, DocumentUploadResponse
from app.services.chunking_service import chunk_pages
from app.services.document_processor import extract_document_pages
from app.services.embedding_service import EmbeddingService
from app.services.vector_store import VectorStoreService
from app.utils.file_validation import compute_sha256, validate_file_content
from app.utils.logging import get_logger

logger = get_logger(__name__)
router = APIRouter(prefix="/api/documents", tags=["Documents"])


def _ingest_document(doc_id: str, storage_path: str, file_type: str, filename: str, repo: DocumentRepository) -> None:
    settings = get_settings()
    repo.update_status(doc_id, "processing")
    page_count = None
    try:
        pages = extract_document_pages(storage_path, file_type)
        page_numbers = [p.page_number for p in pages if p.page_number is not None]
        page_count = max(page_numbers) if page_numbers else None

        chunks = chunk_pages(
            pages=pages,
            document_id=doc_id,
            filename=filename,
            chunk_size=settings.CHUNK_SIZE,
            chunk_overlap=settings.CHUNK_OVERLAP,
        )
        if not chunks:
            raise ValueError("No text chunks could be generated from the document.")

        embedding_service = EmbeddingService()
        embeddings = embedding_service.embed_texts([c.text for c in chunks])

        vector_store = VectorStoreService()
        vector_store.upsert_chunks(chunks, embeddings, settings.DEFAULT_WORKSPACE_ID)

        repo.update_status(
            doc_id,
            status="completed",
            chunk_count=len(chunks),
            page_count=page_count,
            error_message=None,
        )
    except Exception as exc:
        logger.error("Ingestion failed for document %s: %s", doc_id, exc)
        repo.update_status(
            doc_id,
            status="failed",
            page_count=page_count,
            error_message=str(exc),
        )


@router.post("/upload", response_model=DocumentUploadResponse)
async def upload_documents(
    files: List[UploadFile] = File(...),
    db: Session = Depends(get_db),
):
    settings = get_settings()
    repo = DocumentRepository(db)
    results: List[DocumentOut] = []

    for file in files:
        raw_bytes = await file.read()
        try:
            safe_name, file_type = validate_file_content(
                file.filename or "document",
                raw_bytes,
                settings.max_upload_size_bytes,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=f"{file.filename}: {exc}") from exc

        content_hash = compute_sha256(raw_bytes)
        existing = repo.get_by_hash(content_hash, settings.DEFAULT_WORKSPACE_ID)
        if existing and existing.processing_status == "completed":
            results.append(DocumentOut.model_validate(existing))
            continue

        doc_id = str(uuid.uuid4())
        upload_dir = Path(settings.UPLOAD_DIRECTORY).resolve()
        upload_dir.mkdir(parents=True, exist_ok=True)
        dest_path = (upload_dir / f"{doc_id}_{safe_name}").resolve()
        if not str(dest_path).startswith(str(upload_dir)):
            raise HTTPException(status_code=400, detail="Invalid file path.")

        dest_path.write_bytes(raw_bytes)

        doc = repo.create(
            id=doc_id,
            workspace_id=settings.DEFAULT_WORKSPACE_ID,
            original_filename=safe_name,
            file_type=file_type,
            file_size=len(raw_bytes),
            content_hash=content_hash,
            processing_status="uploaded",
            storage_path=str(dest_path),
        )

        _ingest_document(doc.id, str(dest_path), file_type, safe_name, repo)
        updated = repo.get(doc.id, settings.DEFAULT_WORKSPACE_ID)
        results.append(DocumentOut.model_validate(updated))

    return DocumentUploadResponse(
        documents=results,
        message=f"Processed {len(results)} document(s).",
    )


@router.get("", response_model=List[DocumentOut])
def list_documents(db: Session = Depends(get_db)):
    settings = get_settings()
    repo = DocumentRepository(db)
    docs = repo.list_by_workspace(settings.DEFAULT_WORKSPACE_ID)
    return [DocumentOut.model_validate(d) for d in docs]


@router.get("/{document_id}", response_model=DocumentOut)
def get_document(document_id: str, db: Session = Depends(get_db)):
    settings = get_settings()
    repo = DocumentRepository(db)
    doc = repo.get(document_id, settings.DEFAULT_WORKSPACE_ID)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    return DocumentOut.model_validate(doc)


@router.delete("/{document_id}")
def delete_document(document_id: str, db: Session = Depends(get_db)):
    settings = get_settings()
    repo = DocumentRepository(db)
    doc = repo.get(document_id, settings.DEFAULT_WORKSPACE_ID)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")

    try:
        VectorStoreService().delete_by_document(document_id, settings.DEFAULT_WORKSPACE_ID)
    except Exception as exc:
        logger.warning("Failed to delete vectors for %s: %s", document_id, exc)

    storage_file = Path(doc.storage_path)
    if storage_file.exists():
        storage_file.unlink(missing_ok=True)

    repo.delete(document_id, settings.DEFAULT_WORKSPACE_ID)
    return {"deleted": True, "document_id": document_id}


@router.post("/{document_id}/reprocess", response_model=DocumentOut)
def reprocess_document(document_id: str, db: Session = Depends(get_db)):
    settings = get_settings()
    repo = DocumentRepository(db)
    doc = repo.get(document_id, settings.DEFAULT_WORKSPACE_ID)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")

    VectorStoreService().delete_by_document(document_id, settings.DEFAULT_WORKSPACE_ID)
    _ingest_document(doc.id, doc.storage_path, doc.file_type, doc.original_filename, repo)
    updated = repo.get(doc.id, settings.DEFAULT_WORKSPACE_ID)
    return DocumentOut.model_validate(updated)
