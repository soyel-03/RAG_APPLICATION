from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.database.repository import DocumentRepository
from app.schemas.document import DocumentSummaryOut
from app.services.llm_service import LLMService
from app.services.summary_service import SummaryService
from app.services.workspace_service import WorkspaceContext, get_workspace_context
from app.utils.logging import get_logger

logger = get_logger(__name__)
router = APIRouter(prefix="/api/documents", tags=["Summarisation"])


@router.post("/{document_id}/summarize", response_model=DocumentSummaryOut)
def summarize_document(
    document_id: str,
    ctx: WorkspaceContext = Depends(get_workspace_context),
    db: Session = Depends(get_db),
):
    repo = DocumentRepository(db)
    doc = repo.get(document_id, ctx.workspace_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    if doc.processing_status != "completed":
        raise HTTPException(
            status_code=400,
            detail="Document must finish indexing before it can be summarised.",
        )

    try:
        service = SummaryService(LLMService())
        result = service.summarize_document(doc.storage_path, doc.file_type, doc.original_filename)
        return DocumentSummaryOut(
            document_id=doc.id,
            filename=doc.original_filename,
            short_summary=result.get("short_summary", ""),
            detailed_summary=result.get("detailed_summary", ""),
            key_points=result.get("key_points", []),
            important_concepts=result.get("important_concepts", []),
            conclusions=result.get("conclusions", []),
            suggested_questions=result.get("suggested_questions", []),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Summarisation failed for document %s: %s", document_id, exc)
        raise HTTPException(
            status_code=500,
            detail="Document summarisation failed. Please try again later.",
        ) from exc
