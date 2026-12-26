from fastapi import APIRouter
from sqlalchemy import text

from app.config import get_settings
from app.database.connection import SessionLocal
from app.services.ocr_service import is_tesseract_available
from app.services.vector_store import VectorStoreService

router = APIRouter(tags=["Health & Settings"])


@router.get("/")
def root():
    return {
        "status": "ok",
        "service": "DocuMind AI",
        "docs": "/docs",
        "health": "/health",
        "ready": "/ready",
    }


@router.get("/health")
def health():
    return {"status": "ok", "service": "DocuMind AI"}


@router.get("/ready")
def ready():
    settings = get_settings()
    db_ok = False
    try:
        db = SessionLocal()
        db.execute(text("SELECT 1"))
        db_ok = True
        db.close()
    except Exception:
        db_ok = False

    chroma_ok = VectorStoreService().health_check()
    jwt_ok = True
    try:
        _ = settings.jwt_secret
    except RuntimeError:
        jwt_ok = False

    return {
        "status": "ready" if (db_ok and chroma_ok and jwt_ok) else "degraded",
        "database": db_ok,
        "chromadb": chroma_ok,
        "jwt_configured": jwt_ok,
        "gemini_configured": bool(settings.GEMINI_API_KEY),
        "tesseract_available": is_tesseract_available(),
    }


@router.get("/api/settings")
def get_public_settings():
    settings = get_settings()
    return {
        "app_name": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "chat_model": settings.GEMINI_CHAT_MODEL,
        "embedding_model": settings.GEMINI_EMBEDDING_MODEL,
        "max_upload_size_mb": settings.MAX_UPLOAD_SIZE_MB,
        "chunk_size": settings.CHUNK_SIZE,
        "chunk_overlap": settings.CHUNK_OVERLAP,
        "retrieval_top_k": settings.RETRIEVAL_TOP_K,
        "gemini_configured": bool(settings.GEMINI_API_KEY),
        "tesseract_available": is_tesseract_available(),
    }
