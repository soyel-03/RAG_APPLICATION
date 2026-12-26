from pathlib import Path
from typing import List
import uuid

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database.connection import get_db
from app.database.repository import DocumentRepository
from app.schemas.document import DocumentOut, DocumentStatusOut, DocumentUploadResponse
from app.services.auth_service import AuthContext, get_current_user
from app.services.bm25_cache import bm25_cache
from app.services.job_queue import ingestion_queue
from app.services.vector_store import VectorStoreService
from app.utils.file_validation import compute_sha256, validate_file_content
from app.utils.logging import get_logger

logger = get_logger(__name__)
router = APIRouter(prefix="/api/documents", tags=["Documents"])


@router.post("/upload", response_model=DocumentUploadResponse, status_code=202)
async def upload_documents(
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
        upload_dir = (Path(settings.resolved_upload_dir).resolve() / workspace_id).resolve()
        upload_dir.mkdir(parents=True, exist_ok=True)
        dest_path = (upload_dir / f"{doc_id}_{safe_name}").resolve()
        if not str(dest_path).startswith(str(upload_dir)):
            raise HTTPException(status_code=400, detail="Invalid file path.")

        dest_path.write_bytes(raw_bytes)
        try:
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
            ingestion_queue.enqueue(doc.id, workspace_id)
        except Exception as exc:
            # Compensating cleanup: avoid orphaned file on disk if DB/queue persistence fails
            dest_path.unlink(missing_ok=True)
            logger.error("Failed to persist upload/job for %s: %s", safe_name, exc)
            raise HTTPException(
                status_code=500,
                detail="Failed to queue uploaded document. Please try again.",
            ) from exc

        results.append(DocumentOut.model_validate(doc))

    return DocumentUploadResponse(
        documents=results,
        message=f"Accepted {len(results)} document(s) for background processing.",
    )


@router.get("", response_model=List[DocumentOut])
def list_documents(
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    current_user: AuthContext = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    repo = DocumentRepository(db)
    docs = repo.list_by_workspace(current_user.workspace_id, limit=limit, offset=offset)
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
        bm25_cache.remove_document(current_user.workspace_id, document_id)
    except Exception as exc:
        logger.error("Vector deletion failed for document %s: %s", document_id, exc)
        raise HTTPException(
            status_code=500,
            detail="Could not remove document vectors. Please retry deletion.",
        ) from exc

    storage_file = Path(doc.storage_path)
    if storage_file.exists():
        storage_file.unlink(missing_ok=True)

    repo.delete(document_id, current_user.workspace_id)
    return {"deleted": True, "document_id": document_id}


@router.post("/{document_id}/reprocess", response_model=DocumentOut, status_code=202)
def reprocess_document(
    document_id: str,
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
    bm25_cache.remove_document(current_user.workspace_id, document_id)
    updated = repo.update_status(doc.id, status="uploaded", chunk_count=0, error_message=None)

    ingestion_queue.enqueue(doc.id, current_user.workspace_id)
    return DocumentOut.model_validate(updated)
