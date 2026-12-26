from contextlib import contextmanager
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import threading
import time
from typing import Any, Dict, List, Optional

from rank_bm25 import BM25Okapi

from app.config import get_settings
from app.utils.logging import get_logger

logger = get_logger(__name__)


def tokenize(text: str) -> List[str]:
    return re.findall(r"[a-zA-Z0-9]+", text.lower())


@contextmanager
def _cross_process_lock(lock_path: Path, timeout_seconds: float = 10.0):
    """
    Portable cross-process file lock (uses fcntl.flock on POSIX/Linux and
    msvcrt.locking on Windows) to serialize snapshot read-modify-write across workers.
    """
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(str(lock_path), os.O_CREAT | os.O_RDWR, 0o666)
    acquired = False
    deadline = time.monotonic() + timeout_seconds
    try:
        while True:
            try:
                if os.name == "nt":
                    import msvcrt

                    os.lseek(fd, 0, os.SEEK_SET)
                    msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                acquired = True
                break
            except (BlockingIOError, OSError):
                if time.monotonic() >= deadline:
                    raise TimeoutError(f"Timed out acquiring BM25 lock {lock_path}")
                time.sleep(0.01)
        yield
    finally:
        if acquired:
            try:
                if os.name == "nt":
                    import msvcrt

                    os.lseek(fd, 0, os.SEEK_SET)
                    msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(fd, fcntl.LOCK_UN)
            except OSError:
                pass
        os.close(fd)


@dataclass
class _WorkspaceLexicalEntry:
    chunks: List[Dict[str, Any]]
    bm25: Optional[BM25Okapi]
    version: float


class WorkspaceBM25Cache:
    """
    Thread-safe AND cross-process-safe, workspace-isolated lexical BM25 cache.
    Uses an OS file lock around snapshot read-modify-write + atomic os.replace()
    so separate worker processes never lose incremental updates.
    """

    def __init__(self, max_workspaces: int = 64):
        self._lock = threading.Lock()
        self._entries: Dict[str, _WorkspaceLexicalEntry] = {}
        self._max_workspaces = max_workspaces

    def _snapshot_path(self, workspace_id: str) -> Path:
        safe_ws = re.sub(r"[^a-zA-Z0-9._-]", "_", workspace_id)
        return Path(get_settings().resolved_bm25_dir) / f"{safe_ws}.json"

    def _lock_path(self, workspace_id: str) -> Path:
        safe_ws = re.sub(r"[^a-zA-Z0-9._-]", "_", workspace_id)
        return Path(get_settings().resolved_bm25_dir) / f"{safe_ws}.lock"

    def _build_bm25(self, chunks: List[Dict[str, Any]]) -> Optional[BM25Okapi]:
        if not chunks:
            return None
        tokenized = [tokenize(c["text"]) for c in chunks]
        return BM25Okapi(tokenized)

    def _persist_snapshot(self, workspace_id: str, chunks: List[Dict[str, Any]]) -> float:
        path = self._snapshot_path(workspace_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = path.with_suffix(f".tmp.{os.getpid()}.{threading.get_ident()}")
        payload = {"version": time.time(), "chunks": chunks}
        tmp_path.write_text(json.dumps(payload), encoding="utf-8")
        os.replace(tmp_path, path)
        return path.stat().st_mtime

    def _load_snapshot(self, workspace_id: str) -> Optional[tuple[List[Dict[str, Any]], float]]:
        path = self._snapshot_path(workspace_id)
        if not path.exists():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            chunks = data.get("chunks")
            if isinstance(chunks, list):
                return chunks, path.stat().st_mtime
        except Exception as exc:
            logger.warning("Corrupt BM25 snapshot for %s, rebuilding: %s", workspace_id, exc)
        return None

    def get_or_build(
        self,
        workspace_id: str,
        loader_fn,
    ) -> tuple[List[Dict[str, Any]], Optional[BM25Okapi]]:
        disk_path = self._snapshot_path(workspace_id)
        disk_mtime = disk_path.stat().st_mtime if disk_path.exists() else 0.0

        with self._lock:
            entry = self._entries.get(workspace_id)
            if entry is not None and (disk_mtime == 0.0 or entry.version >= disk_mtime):
                return entry.chunks, entry.bm25

        with _cross_process_lock(self._lock_path(workspace_id)):
            snap = self._load_snapshot(workspace_id)
            if snap is not None:
                chunks, version = snap
            else:
                chunks = loader_fn()
                version = self._persist_snapshot(workspace_id, chunks)

        bm25 = self._build_bm25(chunks)
        with self._lock:
            if len(self._entries) >= self._max_workspaces:
                oldest_key = next(iter(self._entries))
                self._entries.pop(oldest_key, None)
            self._entries[workspace_id] = _WorkspaceLexicalEntry(
                chunks=chunks,
                bm25=bm25,
                version=version,
            )
            return chunks, bm25

    def upsert_document_chunks(
        self,
        workspace_id: str,
        document_id: str,
        new_chunks: List[Dict[str, Any]],
    ) -> None:
        """Cross-process-safe incremental replacement of a document's chunks."""
        with _cross_process_lock(self._lock_path(workspace_id)):
            snap = self._load_snapshot(workspace_id)
            base_chunks = snap[0] if snap is not None else []
            remaining = [
                c for c in base_chunks if c.get("metadata", {}).get("document_id") != document_id
            ]
            updated = remaining + new_chunks
            version = self._persist_snapshot(workspace_id, updated)

        bm25 = self._build_bm25(updated)
        with self._lock:
            self._entries[workspace_id] = _WorkspaceLexicalEntry(
                chunks=updated,
                bm25=bm25,
                version=version,
            )

    def remove_document(self, workspace_id: str, document_id: str) -> None:
        """Cross-process-safe incremental removal of a document's chunks."""
        with _cross_process_lock(self._lock_path(workspace_id)):
            snap = self._load_snapshot(workspace_id)
            if snap is None:
                with self._lock:
                    self._entries.pop(workspace_id, None)
                return
            base_chunks = snap[0]
            updated = [
                c for c in base_chunks if c.get("metadata", {}).get("document_id") != document_id
            ]
            version = self._persist_snapshot(workspace_id, updated)

        bm25 = self._build_bm25(updated)
        with self._lock:
            self._entries[workspace_id] = _WorkspaceLexicalEntry(
                chunks=updated,
                bm25=bm25,
                version=version,
            )

    def invalidate_workspace(self, workspace_id: str) -> None:
        with self._lock:
            self._entries.pop(workspace_id, None)
        with _cross_process_lock(self._lock_path(workspace_id)):
            path = self._snapshot_path(workspace_id)
            if path.exists():
                path.unlink(missing_ok=True)


bm25_cache = WorkspaceBM25Cache()
