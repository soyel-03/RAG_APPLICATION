"""
Standalone DocuMind AI Background Worker.

Run this as a separate Render Background Worker service (or local process) when
WORKER_MODE=external is set on the FastAPI web service:
    python worker.py
"""
import signal
import sys
import time

from app.config import get_settings
from app.database.connection import init_db
from app.services.job_queue import ingestion_queue
from app.utils.logging import get_logger

logger = get_logger("documind-worker")
_running = True


def _handle_signal(signum, frame):
    global _running
    logger.info("Received signal %s; shutting down worker gracefully...", signum)
    _running = False


def main() -> int:
    signal.signal(signal.SIGINT, _handle_signal)
    signal.signal(signal.SIGTERM, _handle_signal)

    settings = get_settings()
    settings.validate_production_config()
    init_db()
    ingestion_queue.start(force_embedded=True)
    logger.info("Standalone ingestion worker started (concurrency=%d).", settings.INGESTION_WORKERS)

    try:
        while _running:
            doc_ids = ingestion_queue.fetch_claimable_document_ids(limit=10)
            for doc_id in doc_ids:
                if not _running:
                    break
                ingestion_queue._submit(doc_id)
            time.sleep(2.0)
    finally:
        ingestion_queue.shutdown()
        logger.info("Standalone ingestion worker stopped.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
