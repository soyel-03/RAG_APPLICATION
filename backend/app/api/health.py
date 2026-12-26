from datetime import datetime, timedelta, timezone
from fastapi import APIRouter
from fastapi.responses import JSONResponse
from sqlalchemy import func, text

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


@router.get("/health/worker")
def worker_health():
    settings = get_settings()
    counts = {"queued": 0, "processing": 0, "completed": 0, "failed": 0}
    active_workers: list[dict] = []
    stale_workers = 0
    db_ok = False

    try:
        from app.database.models import IngestionJob, WorkerHeartbeat

        db = SessionLocal()
        try:
            db.execute(text("SELECT 1"))
            db_ok = True

            rows = (
                db.query(IngestionJob.status, func.count(IngestionJob.id))
                .group_by(IngestionJob.status)
                .all()
            )
            for status_name, cnt in rows:
                counts[str(status_name)] = int(cnt)

            now = datetime.now(timezone.utc)
            cutoff = now - timedelta(seconds=settings.WORKER_STALE_THRESHOLD_SECONDS)
            workers = db.query(WorkerHeartbeat).filter(WorkerHeartbeat.status == "active").all()
            for w in workers:
                last_seen = w.last_seen_at
                if last_seen.tzinfo is None:
                    last_seen = last_seen.replace(tzinfo=timezone.utc)
                if last_seen >= cutoff:
                    active_workers.append(
                        {
                            "worker_id": w.worker_id,
                            "mode": w.mode,
                            "concurrency": w.concurrency,
                            "last_seen_at": last_seen.isoformat(),
                        }
                    )
                else:
                    stale_workers += 1
        finally:
            db.close()
    except Exception:
        return JSONResponse(
            status_code=503,
            content={
                "status": "unhealthy",
                "database": False,
                "worker_mode": settings.WORKER_MODE,
                "active_workers": 0,
                "stale_workers": 0,
                "workers": [],
                "queue": counts,
            },
        )

    is_healthy = db_ok and len(active_workers) > 0
    payload = {
        "status": "ok" if is_healthy else "degraded",
        "database": db_ok,
        "worker_mode": settings.WORKER_MODE,
        "active_workers": len(active_workers),
        "stale_workers": stale_workers,
        "stale_threshold_seconds": settings.WORKER_STALE_THRESHOLD_SECONDS,
        "workers": active_workers,
        "queue": counts,
    }
    if not is_healthy:
        return JSONResponse(status_code=503, content=payload)
    return payload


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
