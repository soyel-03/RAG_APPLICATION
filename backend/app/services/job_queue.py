from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import os
import threading
import time
from typing import Optional
import uuid

from sqlalchemy import and_, or_, update

from app.config import get_settings
from app.database.connection import SessionLocal
from app.database.models import Document, IngestionJob, utc_now
from app.database.repository import DocumentRepository
from app.services.bm25_cache import bm25_cache
from app.services.chunking_service import chunk_pages
from app.services.document_processor import extract_document_pages
from app.services.embedding_service import EmbeddingService
from app.services.vector_store import VectorStoreService
from app.utils.logging import get_logger

logger = get_logger(__name__)


def _sanitize_error(exc: Exception) -> str:
    """Return a safe, user-readable error message without leaking internal paths or traces."""
    if isinstance(exc, ValueError):
        return str(exc)[:300]
    msg = str(exc)
    if "GEMINI_API_KEY" in msg:
        return "GEMINI_API_KEY is not configured on the server."
    if "Tesseract" in msg:
        return "OCR engine is unavailable for this scanned document."
    return "Document processing failed. Please verify the file and try reprocessing."


class DurableIngestionQueue:
    """
    Persistent DB-backed ingestion queue with atomic job claiming, lease expiration
    recovery, bounded worker concurrency, and automatic retry handling.
    """

    def __init__(self):
        self._executor: Optional[ThreadPoolExecutor] = None
        self._lock = threading.Lock()
        self._active_docs: set[str] = set()
        self._shutting_down = False
        self._worker_instance_id = f"worker-{os.getpid()}-{uuid.uuid4().hex[:6]}"

    def start(self) -> None:
        settings = get_settings()
        with self._lock:
            self._shutting_down = False
            if self._executor is None:
                self._executor = ThreadPoolExecutor(
                    max_workers=max(1, settings.INGESTION_WORKERS),
                    thread_name_prefix="documind-worker",
                )
        self.recover_pending_jobs()

    def shutdown(self) -> None:
        with self._lock:
            self._shutting_down = True
            executor = self._executor
            self._executor = None
        if executor is not None:
            executor.shutdown(wait=False, cancel_futures=False)

    def claim_job(self, db, document_id: str, worker_id: Optional[str] = None) -> bool:
        """
        Atomically claim a queued or lease-expired job so two workers can never
        process the same document simultaneously.
        """
        settings = get_settings()
        now = utc_now()
        lease_until = now + timedelta(seconds=settings.INGESTION_LEASE_SECONDS)
        wid = worker_id or f"{self._worker_instance_id}-{threading.get_ident()}"

        stmt = (
            update(IngestionJob)
            .where(
                IngestionJob.document_id == document_id,
                or_(
                    IngestionJob.status == "queued",
                    and_(
                        IngestionJob.status == "processing",
                        or_(
                            IngestionJob.lease_expires_at.is_(None),
                            IngestionJob.lease_expires_at < now,
                        ),
                    ),
                ),
            )
            .values(
                status="processing",
                worker_id=wid,
                lease_expires_at=lease_until,
                attempts=IngestionJob.attempts + 1,
                updated_at=now,
            )
        )
        result = db.execute(stmt)
        db.commit()
        return result.rowcount == 1

    def enqueue(self, document_id: str, workspace_id: str) -> None:
        """Persist a job in ingestion_jobs and submit it to the bounded worker pool."""
        settings = get_settings()
        db = SessionLocal()
        try:
            job = db.query(IngestionJob).filter(IngestionJob.document_id == document_id).first()
            if job:
                if job.status in {"queued", "processing"} and document_id in self._active_docs:
                    return
                job.status = "queued"
                job.worker_id = None
                job.lease_expires_at = None
                job.attempts = 0
                job.max_attempts = settings.INGESTION_MAX_RETRIES
                job.last_error = None
                job.updated_at = utc_now()
            else:
                job = IngestionJob(
                    document_id=document_id,
                    workspace_id=workspace_id,
                    status="queued",
                    attempts=0,
                    max_attempts=settings.INGESTION_MAX_RETRIES,
                )
                db.add(job)
            db.commit()
        finally:
            db.close()

        self._submit(document_id)

    def recover_pending_jobs(self) -> None:
        """Re-enqueue any queued jobs or abandoned processing jobs with expired leases."""
        now = utc_now()
        db = SessionLocal()
        try:
            pending = (
                db.query(IngestionJob)
                .filter(
                    or_(
                        IngestionJob.status == "queued",
                        and_(
                            IngestionJob.status == "processing",
                            or_(
                                IngestionJob.lease_expires_at.is_(None),
                                IngestionJob.lease_expires_at < now,
                            ),
                        ),
                    )
                )
                .order_by(IngestionJob.created_at.asc())
                .all()
            )
            doc_ids = [j.document_id for j in pending]
        finally:
            db.close()

        if doc_ids:
            logger.info("Recovering %d pending/expired ingestion job(s).", len(doc_ids))
            for doc_id in doc_ids:
                self._submit(doc_id)

    def _submit(self, document_id: str) -> None:
        with self._lock:
            if self._shutting_down:
                return
            if self._executor is None:
                settings = get_settings()
                self._executor = ThreadPoolExecutor(
                    max_workers=max(1, settings.INGESTION_WORKERS),
                    thread_name_prefix="documind-worker",
                )
            if document_id in self._active_docs:
                return
            self._active_docs.add(document_id)
            self._executor.submit(self._process_job, document_id)

    def _process_job(self, document_id: str) -> None:
        settings = get_settings()
        try:
            while not self._shutting_down:
                db = SessionLocal()
                page_count: Optional[int] = None
                try:
                    if not self.claim_job(db, document_id):
                        return

                    doc = db.query(Document).filter(Document.id == document_id).first()
                    if not doc:
                        return

                    repo = DocumentRepository(db)
                    repo.update_status(doc.id, "processing")

                    pages = extract_document_pages(doc.storage_path, doc.file_type)
                    page_numbers = [p.page_number for p in pages if p.page_number is not None]
                    page_count = max(page_numbers) if page_numbers else None

                    chunks = chunk_pages(
                        pages=pages,
                        document_id=doc.id,
                        filename=doc.original_filename,
                        chunk_size=settings.CHUNK_SIZE,
                        chunk_overlap=settings.CHUNK_OVERLAP,
                    )
                    if not chunks:
                        raise ValueError("No text chunks could be generated from the document.")

                    embedding_service = EmbeddingService()
                    embeddings = embedding_service.embed_texts([c.text for c in chunks])

                    vector_store = VectorStoreService()
                    vector_store.delete_by_document(doc.id, doc.workspace_id)
                    vector_store.upsert_chunks(chunks, embeddings, doc.workspace_id)

                    # Incrementally update the cached BM25 lexical index for this workspace
                    bm25_cache.upsert_document_chunks(
                        doc.workspace_id,
                        doc.id,
                        [
                            {
                                "chunk_id": c.chunk_id,
                                "text": c.text,
                                "metadata": {
                                    "document_id": c.document_id,
                                    "workspace_id": doc.workspace_id,
                                    "filename": c.filename,
                                    "chunk_index": c.chunk_index,
                                    **({"page_number": c.page_number} if c.page_number is not None else {}),
                                },
                            }
                            for c in chunks
                        ],
                    )

                    repo.update_status(
                        doc.id,
                        status="completed",
                        chunk_count=len(chunks),
                        page_count=page_count,
                        error_message=None,
                    )
                    job = db.query(IngestionJob).filter(IngestionJob.document_id == document_id).first()
                    if job:
                        job.status = "completed"
                        job.lease_expires_at = None
                        job.last_error = None
                        job.updated_at = utc_now()
                        db.commit()
                    return

                except Exception as exc:
                    safe_msg = _sanitize_error(exc)
                    logger.error("Ingestion job failed for %s: %s", document_id, exc)
                    job = db.query(IngestionJob).filter(IngestionJob.document_id == document_id).first()
                    non_retryable = isinstance(exc, (ValueError, FileNotFoundError))
                    can_retry = (
                        job is not None
                        and not non_retryable
                        and job.attempts < job.max_attempts
                        and not self._shutting_down
                    )
                    if can_retry and job is not None:
                        attempt_num = job.attempts
                        job.status = "queued"
                        job.worker_id = None
                        job.lease_expires_at = None
                        job.last_error = safe_msg
                        job.updated_at = utc_now()
                        db.commit()
                        db.close()
                        time.sleep(min(2.0 ** attempt_num, 8.0))
                        continue

                    if job is not None:
                        job.status = "failed"
                        job.lease_expires_at = None
                        job.last_error = safe_msg
                        job.updated_at = utc_now()
                    DocumentRepository(db).update_status(
                        document_id,
                        status="failed",
                        chunk_count=0,
                        page_count=page_count,
                        error_message=safe_msg,
                    )
                    db.commit()
                    return
                finally:
                    try:
                        db.close()
                    except Exception:
                        pass
        finally:
            with self._lock:
                self._active_docs.discard(document_id)


ingestion_queue = DurableIngestionQueue()
