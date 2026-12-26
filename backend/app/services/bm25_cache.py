from dataclasses import dataclass
import re
import threading
from typing import Any, Dict, List, Optional

from rank_bm25 import BM25Okapi


def tokenize(text: str) -> List[str]:
    return re.findall(r"[a-zA-Z0-9]+", text.lower())


@dataclass
class _WorkspaceLexicalEntry:
    chunks: List[Dict[str, Any]]
    bm25: Optional[BM25Okapi]


class WorkspaceBM25Cache:
    """
    Thread-safe, workspace-isolated lexical BM25 cache.
    Avoids rebuilding BM25 on every query while supporting incremental
    document updates and strict workspace isolation.
    """

    def __init__(self, max_workspaces: int = 64):
        self._lock = threading.Lock()
        self._entries: Dict[str, _WorkspaceLexicalEntry] = {}
        self._max_workspaces = max_workspaces

    def _build_bm25(self, chunks: List[Dict[str, Any]]) -> Optional[BM25Okapi]:
        if not chunks:
            return None
        tokenized = [tokenize(c["text"]) for c in chunks]
        return BM25Okapi(tokenized)

    def get_or_build(
        self,
        workspace_id: str,
        loader_fn,
    ) -> tuple[List[Dict[str, Any]], Optional[BM25Okapi]]:
        with self._lock:
            entry = self._entries.get(workspace_id)
            if entry is not None:
                return entry.chunks, entry.bm25

        chunks = loader_fn()
        bm25 = self._build_bm25(chunks)

        with self._lock:
            if len(self._entries) >= self._max_workspaces:
                oldest_key = next(iter(self._entries))
                self._entries.pop(oldest_key, None)
            self._entries[workspace_id] = _WorkspaceLexicalEntry(chunks=chunks, bm25=bm25)
            return chunks, bm25

    def upsert_document_chunks(
        self,
        workspace_id: str,
        document_id: str,
        new_chunks: List[Dict[str, Any]],
    ) -> None:
        """Incrementally replace a document's chunks in the cached workspace index."""
        with self._lock:
            entry = self._entries.get(workspace_id)
            if entry is None:
                return
            remaining = [
                c for c in entry.chunks if c.get("metadata", {}).get("document_id") != document_id
            ]
            updated = remaining + new_chunks
            self._entries[workspace_id] = _WorkspaceLexicalEntry(
                chunks=updated,
                bm25=self._build_bm25(updated),
            )

    def remove_document(self, workspace_id: str, document_id: str) -> None:
        """Incrementally remove a deleted/reprocessed document from the cached index."""
        with self._lock:
            entry = self._entries.get(workspace_id)
            if entry is None:
                return
            updated = [
                c for c in entry.chunks if c.get("metadata", {}).get("document_id") != document_id
            ]
            self._entries[workspace_id] = _WorkspaceLexicalEntry(
                chunks=updated,
                bm25=self._build_bm25(updated),
            )

    def invalidate_workspace(self, workspace_id: str) -> None:
        with self._lock:
            self._entries.pop(workspace_id, None)


bm25_cache = WorkspaceBM25Cache()
