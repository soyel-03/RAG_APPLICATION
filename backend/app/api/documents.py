from pathlib import Path
from typing import List
import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, UploadFile
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database.connection import SessionLocal, get_db
from app.database.repository import DocumentRepository
from app.schemas.document import DocumentOut, DocumentStatusOut, DocumentUploadResponse
from app.services.auth_service import AuthContext, get_current_user
from app.services.chunking_service import chunk_pages
from app.services.document_processor import extract_document_pages
from app.services.embedding_service import EmbeddingService
from app.services.vector_store import VectorStoreService
from app.utils.file_validation import compute_sha256, validate_file_content
from app.utils.logging import get_logger

logger = get_logger(__name__)
router = APIRouter(prefix="/api/documents", tags=["Documents"])


def run_ingestion_job(
    doc_id: str,
    workspace_id: str,
    storage_path: str,
    file_type: str,
    filename: str,
) -> None:
    """Background ingestion pipeline with its own isolated DB session."""
    settings = get_settings()
    db = SessionLocal()
    repo = DocumentRepository(db)
    page_count = None
    try:
        repo.update_status(doc_id, "processing")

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
        # Ensure clean state if retrying/reprocessing
        vector_store.delete_by_document(doc_id, workspace_id)
        vector_store.upsert_chunks(chunks, embeddings, workspace_id)

        repo.update_status(
            doc_id,
            status="completed",
            chunk_count=len(chunks),
            page_count=page_count,
            error_message=None,
        )
    except Exception as exc:
        logger.error("Background ingestion failed for document %s: %s", doc_id, exc)
        repo.update_status(
            doc_id,
            status="failed",
            chunk_count=0,
            page_count=page_count,
            error_message=str(exc),
        )
    finally:
        db.close()


@router.post("/upload", response_model=DocumentUploadResponse, status_code=202)
async def upload_documents(
    background_tasks: BackgroundTasks,
    files: List[UploadFile] = File(...),
    current_user: AuthContext = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    settings = get_settings()
    repo = DocumentRepository(db)
    workspace_id = current_user.workspace_id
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
        existing = repo.get_by_hash(content_hash, workspace_id)
        if existing and existing.processing_status in {"completed", "processing", "uploaded"}:
            results.append(DocumentOut.model_validate(existing))
            continue

        doc_id = str(uuid.uuid4())
        upload_dir = (Path(settings.UPLOAD_DIRECTORY).resolve() / workspace_id).resolve()
        upload_dir.mkdir(parents=True, exist_ok=True)
        dest_path = (upload_dir / f"{doc_id}_{safe_name}").resolve()
        if not str(dest_path).startswith(str(upload_dir)):
            raise HTTPException(status_code=400, detail="Invalid file path.")

        dest_path.write_bytes(raw_bytes)

        doc = repo.create(
            id=doc_id,
            workspace_id=workspace_id,
            original_filename=safe_name,
            file_type=file_type,
            file_size=len(raw_bytes),
            content_hash=content_hash,
            processing_status="uploaded",
            storage_path=str(dest_path),
        )

        background_tasks.add_task(
            run_ingestion_job,
            doc.id,
            workspace_id,
            str(dest_path),
            file_type,
            safe_name,
        )
        results.append(DocumentOut.model_validate(doc))

    return DocumentUploadResponse(
        documents=results,
        message=f"Accepted {len(results)} document(s) for background processing.",
    )


@router.get("", response_model=List[DocumentOut])
def list_documents(
    current_user: AuthContext = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    repo = DocumentRepository(db)
    docs = repo.list_by_workspace(current_user.workspace_id)
    return [DocumentOut.model_validate(d) for d in docs]


@router.get("/{document_id}", response_model=DocumentOut)
def get_document(
    document_id: str,
    current_user: AuthContext = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    repo = DocumentRepository(db)
    doc = repo.get(document_id, current_user.workspace_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    return DocumentOut.model_validate(doc)


@router.get("/{document_id}/status", response_model=DocumentStatusOut)
def get_document_status(
    document_id: str,
    current_user: AuthContext = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    repo = DocumentRepository(db)
    doc = repo.get(document_id, current_user.workspace_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    return DocumentStatusOut.model_validate(doc)


@router.delete("/{document_id}")
def delete_document(
    document_id: str,
    current_user: AuthContext = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    repo = DocumentRepository(db)
    doc = repo.get(document_id, current_user.workspace_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")

    try:
        VectorStoreService().delete_by_document(document_id, current_user.workspace_id)
    except Exception as exc:
        logger.warning("Failed to delete vectors for %s: %s", document_id, exc)

    storage_file = Path(doc.storage_path)
    if storage_file.exists():
        storage_file.unlink(missing_ok=True)

    repo.delete(document_id, current_user.workspace_id)
    return {"deleted": True, "document_id": document_id}


@router.post("/{document_id}/reprocess", response_model=DocumentOut, status_code=202)
def reprocess_document(
    document_id: str,
    background_tasks: BackgroundTasks,
    current_user: AuthContext = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    repo = DocumentRepository(db)
    doc = repo.get(document_id, current_user.workspace_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    if doc.processing_status == "processing":
        return DocumentOut.model_validate(doc)

    VectorStoreService().delete_by_document(document_id, current_user.workspace_id)
    updated = repo.update_status(doc.id, status="uploaded", chunk_count=0, error_message=None)

    background_tasks.add_task(
        run_ingestion_job,
        doc.id,
        current_user.workspace_id,
        doc.storage_path,
        doc.file_type,
        doc.original_filename,
    )
    return DocumentOut.model_validate(updated)
