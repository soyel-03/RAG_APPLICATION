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
from app.database.models import Document, IngestionJob, WorkerHeartbeat, utc_now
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
    Persistent DB-backed ingestion queue with atomic job claiming, lease renewal
    heartbeats, worker liveness heartbeats, crash recovery, bounded retries, and
    support for both embedded and standalone (worker.py) execution.
    """

    def __init__(self):
        self._executor: Optional[ThreadPoolExecutor] = None
        self._lock = threading.Lock()
        self._active_docs: set[str] = set()
        self._shutting_down = False
        self._worker_instance_id = f"worker-{os.getpid()}-{uuid.uuid4().hex[:6]}"
        self._hb_stop: Optional[threading.Event] = None
        self._hb_thread: Optional[threading.Thread] = None

    def register_worker_heartbeat(self, mode: str) -> None:
        settings = get_settings()
        now = utc_now()
        db = SessionLocal()
        try:
            row = (
                db.query(WorkerHeartbeat)
                .filter(WorkerHeartbeat.worker_id == self._worker_instance_id)
                .first()
            )
            if row:
                row.mode = mode
                row.status = "active"
                row.concurrency = max(1, settings.INGESTION_WORKERS)
                row.last_seen_at = now
            else:
                db.add(
                    WorkerHeartbeat(
                        worker_id=self._worker_instance_id,
                        mode=mode,
                        status="active",
                        concurrency=max(1, settings.INGESTION_WORKERS),
                        last_seen_at=now,
                        started_at=now,
                    )
                )
            db.commit()
        except Exception as exc:
            logger.warning("Worker heartbeat registration failed: %s", exc)
        finally:
            db.close()

    def mark_worker_stopped(self) -> None:
        db = SessionLocal()
        try:
            row = (
                db.query(WorkerHeartbeat)
                .filter(WorkerHeartbeat.worker_id == self._worker_instance_id)
                .first()
            )
            if row:
                row.status = "stopped"
                row.last_seen_at = utc_now()
                db.commit()
        except Exception:
            pass
        finally:
            db.close()

    def _start_worker_heartbeat_loop(self, mode: str) -> None:
        if self._hb_thread is not None and self._hb_thread.is_alive():
            return
        self.register_worker_heartbeat(mode)
        stop_ev = threading.Event()
        self._hb_stop = stop_ev
        interval = max(5, get_settings().WORKER_HEARTBEAT_INTERVAL_SECONDS)

        def _beat():
            while not stop_ev.wait(interval):
                if self._shutting_down:
                    break
                self.register_worker_heartbeat(mode)

        t = threading.Thread(target=_beat, name="worker-liveness-hb", daemon=True)
        t.start()
        self._hb_thread = t

    def start(self, force_embedded: bool = False) -> None:
        settings = get_settings()
        if not force_embedded and settings.WORKER_MODE.lower() == "external":
            logger.info("WORKER_MODE=external: FastAPI will enqueue jobs to DB for standalone worker.")
            return

        mode = "external" if force_embedded else "embedded"
        with self._lock:
            self._shutting_down = False
            if self._executor is None:
                self._executor = ThreadPoolExecutor(
                    max_workers=max(1, settings.INGESTION_WORKERS),
                    thread_name_prefix="documind-worker",
                )
        self._start_worker_heartbeat_loop(mode)
        self.recover_pending_jobs()

    def shutdown(self) -> None:
        with self._lock:
            self._shutting_down = True
            executor = self._executor
            self._executor = None
            hb_stop = self._hb_stop
            hb_thread = self._hb_thread
            self._hb_stop = None
            self._hb_thread = None

        if hb_stop is not None:
            hb_stop.set()
        if hb_thread is not None:
            hb_thread.join(timeout=1.5)
        if executor is not None:
            executor.shutdown(wait=True, cancel_futures=False)
        self.mark_worker_stopped()

    def _make_worker_id(self, worker_id: Optional[str] = None) -> str:
        return worker_id or f"{self._worker_instance_id}-{threading.get_ident()}"

    def claim_job(self, db, document_id: str, worker_id: Optional[str] = None) -> bool:
        """
        Atomically claim a queued or lease-expired job so two workers can never
        process the same document simultaneously.
        """
        settings = get_settings()
        now = utc_now()
        lease_until = now + timedelta(seconds=settings.INGESTION_LEASE_SECONDS)
        wid = self._make_worker_id(worker_id)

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

    def renew_lease(self, db, document_id: str, worker_id: str) -> bool:
        """Extend lease_expires_at for an actively running job owned by worker_id."""
        settings = get_settings()
        now = utc_now()
        lease_until = now + timedelta(seconds=settings.INGESTION_LEASE_SECONDS)
        stmt = (
            update(IngestionJob)
            .where(
                IngestionJob.document_id == document_id,
                IngestionJob.status == "processing",
                IngestionJob.worker_id == worker_id,
            )
            .values(lease_expires_at=lease_until, updated_at=now)
        )
        result = db.execute(stmt)
        db.commit()
        return result.rowcount == 1

    def is_lease_owned(self, db, document_id: str, worker_id: str) -> bool:
        """Check whether worker_id currently owns an active processing lease."""
        now = utc_now()
        row = (
            db.query(IngestionJob.id)
            .filter(
                IngestionJob.document_id == document_id,
                IngestionJob.status == "processing",
                IngestionJob.worker_id == worker_id,
                or_(
                    IngestionJob.lease_expires_at.is_(None),
                    IngestionJob.lease_expires_at >= now,
                ),
            )
            .first()
        )
        return row is not None

    def complete_job_if_owned(self, db, document_id: str, worker_id: str) -> bool:
        """Mark job completed ONLY if worker_id still owns the active processing lease."""
        now = utc_now()
        stmt = (
            update(IngestionJob)
            .where(
                IngestionJob.document_id == document_id,
                IngestionJob.status == "processing",
                IngestionJob.worker_id == worker_id,
            )
            .values(
                status="completed",
                lease_expires_at=None,
                last_error=None,
                updated_at=now,
            )
        )
        result = db.execute(stmt)
        db.commit()
        return result.rowcount == 1

    def enqueue(self, document_id: str, workspace_id: str) -> None:
        """Persist a job in ingestion_jobs and dispatch if running in embedded mode."""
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

        if settings.WORKER_MODE.lower() != "external":
            self._submit(document_id)

    def fetch_claimable_document_ids(self, limit: int = 10) -> list[str]:
        """Return document_ids that are queued or have expired processing leases."""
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
                .limit(limit)
                .all()
            )
            return [j.document_id for j in pending]
        finally:
            db.close()

    def recover_pending_jobs(self) -> None:
        """Re-enqueue any queued jobs or abandoned processing jobs with expired leases."""
        doc_ids = self.fetch_claimable_document_ids(limit=100)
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

    def _start_heartbeat(
        self, document_id: str, worker_id: str
    ) -> tuple[threading.Event, threading.Event, threading.Thread]:
        stop_event = threading.Event()
        lease_lost_event = threading.Event()
        interval = max(5, get_settings().INGESTION_HEARTBEAT_SECONDS)

        def _beat():
            while not stop_event.wait(interval):
                if self._shutting_down:
                    break
                hb_db = SessionLocal()
                try:
                    if not self.renew_lease(hb_db, document_id, worker_id):
                        logger.warning(
                            "Worker %s lost lease during heartbeat for %s.",
                            worker_id,
                            document_id,
                        )
                        lease_lost_event.set()
                        break
                except Exception as exc:
                    logger.warning("Lease heartbeat failed for %s: %s", document_id, exc)
                finally:
                    hb_db.close()

        t = threading.Thread(target=_beat, name=f"lease-hb-{document_id[:8]}", daemon=True)
        t.start()
        return stop_event, lease_lost_event, t

    def _process_job(self, document_id: str) -> None:
        settings = get_settings()
        try:
            while not self._shutting_down:
                db = SessionLocal()
                page_count: Optional[int] = None
                worker_id = self._make_worker_id()
                hb_stop: Optional[threading.Event] = None
                lease_lost: Optional[threading.Event] = None
                hb_thread: Optional[threading.Thread] = None
                try:
                    if not self.claim_job(db, document_id, worker_id=worker_id):
                        return

                    hb_stop, lease_lost, hb_thread = self._start_heartbeat(document_id, worker_id)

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

                    if lease_lost.is_set() or not self.is_lease_owned(db, doc.id, worker_id):
                        logger.warning("Worker %s lost lease before embedding for %s.", worker_id, doc.id)
                        return

                    embedding_service = EmbeddingService()
                    embeddings = embedding_service.embed_texts([c.text for c in chunks])

                    # Verify ownership before publishing vector or BM25 changes
                    if lease_lost.is_set() or not self.is_lease_owned(db, doc.id, worker_id):
                        logger.warning(
                            "Worker %s lost lease before indexing for %s; aborting vector/BM25 publish.",
                            worker_id,
                            doc.id,
                        )
                        return

                    vector_store = VectorStoreService()
                    vector_store.delete_by_document(doc.id, doc.workspace_id)
                    vector_store.upsert_chunks(chunks, embeddings, doc.workspace_id)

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

                    # Verify we still hold the lease before finalizing completion
                    if lease_lost.is_set() or not self.complete_job_if_owned(db, doc.id, worker_id):
                        logger.warning(
                            "Worker %s lost lease for document %s before completion; skipping status overwrite.",
                            worker_id,
                            doc.id,
                        )
                        return

                    repo.update_status(
                        doc.id,
                        status="completed",
                        chunk_count=len(chunks),
                        page_count=page_count,
                        error_message=None,
                    )
                    return

                except Exception as exc:
                    if lease_lost is not None and lease_lost.is_set():
                        logger.warning("Worker %s lost lease for %s during exception; skipping failure update.", worker_id, document_id)
                        return
                    safe_msg = _sanitize_error(exc)
                    logger.error("Ingestion job failed for %s: %s", document_id, exc)
                    job = (
                        db.query(IngestionJob)
                        .filter(
                            IngestionJob.document_id == document_id,
                            IngestionJob.worker_id == worker_id,
                            IngestionJob.status == "processing",
                        )
                        .first()
                    )
                    if job is None:
                        return

                    non_retryable = isinstance(exc, (ValueError, FileNotFoundError))
                    can_retry = (
                        not non_retryable
                        and job.attempts < job.max_attempts
                        and not self._shutting_down
                    )
                    if can_retry:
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
                    if hb_stop is not None:
                        hb_stop.set()
                    if hb_thread is not None:
                        hb_thread.join(timeout=1.0)
                    try:
                        db.close()
                    except Exception:
                        pass
        finally:
            with self._lock:
                self._active_docs.discard(document_id)


ingestion_queue = DurableIngestionQueue()
