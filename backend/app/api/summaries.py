from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database.connection import get_db
from app.database.repository import DocumentRepository
from app.schemas.document import DocumentSummaryOut
from app.services.llm_service import LLMService
from app.services.summary_service import SummaryService

router = APIRouter(prefix="/api/documents", tags=["Summarisation"])


@router.post("/{document_id}/summarize", response_model=DocumentSummaryOut)
def summarize_document(document_id: str, db: Session = Depends(get_db)):
    settings = get_settings()
    repo = DocumentRepository(db)
    doc = repo.get(document_id, settings.DEFAULT_WORKSPACE_ID)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")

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
        raise HTTPException(status_code=500, detail=f"Summarisation failed: {exc}") from exc
