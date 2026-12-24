from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
import chromadb

from app.config import get_settings
from app.services.chunking_service import TextChunk
from app.utils.logging import get_logger

logger = get_logger(__name__)


class VectorStoreService:
    """Dedicated ChromaDB persistent vector database service."""

    def __init__(self):
        self.settings = get_settings()
        self._client: Optional[chromadb.PersistentClient] = None
        self._collection = None

    @property
    def client(self) -> chromadb.PersistentClient:
        if self._client is None:
            self._client = chromadb.PersistentClient(path=self.settings.CHROMA_PERSIST_DIRECTORY)
        return self._client

    @property
    def collection(self):
        if self._collection is None:
            self._collection = self.client.get_or_create_collection(
                name=self.settings.CHROMA_COLLECTION_NAME,
                metadata={"hnsw:space": "cosine"},
            )
        return self._collection

    def health_check(self) -> bool:
        try:
            self.client.heartbeat()
            _ = self.collection.count()
            return True
        except Exception as exc:
            logger.error("ChromaDB health check failed: %s", exc)
            return False

    def upsert_chunks(
        self,
        chunks: List[TextChunk],
        embeddings: List[List[float]],
        workspace_id: str,
    ) -> int:
        if not chunks:
            return 0
        if len(chunks) != len(embeddings):
            raise ValueError("Chunks and embeddings count mismatch.")

        now_iso = datetime.now(timezone.utc).isoformat()
        ids = [c.chunk_id for c in chunks]
        documents = [c.text for c in chunks]
        metadatas: List[Dict[str, Any]] = []
        for c in chunks:
            meta: Dict[str, Any] = {
                "document_id": c.document_id,
                "workspace_id": workspace_id,
                "filename": c.filename,
                "chunk_index": c.chunk_index,
                "uploaded_at": now_iso,
            }
            if c.page_number is not None:
                meta["page_number"] = c.page_number
            metadatas.append(meta)

        self.collection.upsert(
            ids=ids,
            embeddings=embeddings,
            documents=documents,
            metadatas=metadatas,
        )
        return len(ids)

    def query(
        self,
        query_embedding: List[float],
        workspace_id: str,
        top_k: int = 6,
        document_ids: Optional[List[str]] = None,
    ) -> List[Dict[str, Any]]:
        """Query ChromaDB with workspace isolation and optional document_id filtering."""
        where_filter: Dict[str, Any]
        if document_ids:
            where_filter = {
                "$and": [
                    {"workspace_id": {"$eq": workspace_id}},
                    {"document_id": {"$in": document_ids}},
                ]
            }
        else:
            where_filter = {"workspace_id": {"$eq": workspace_id}}

        count = self.collection.count()
        if count == 0:
            return []

        n_results = min(top_k, count)
        results = self.collection.query(
            query_embeddings=[query_embedding],
            n_results=n_results,
            where=where_filter,
            include=["documents", "metadatas", "distances"],
        )

        docs = results.get("documents", [[]])[0]
        metas = results.get("metadatas", [[]])[0]
        distances = results.get("distances", [[]])[0]
        ids = results.get("ids", [[]])[0]

        items: List[Dict[str, Any]] = []
        for chunk_id, text, meta, dist in zip(ids, docs, metas, distances):
            # Cosine distance in [0, 2]; similarity = 1 - distance
            similarity = max(0.0, 1.0 - float(dist))
            items.append(
                {
                    "chunk_id": chunk_id,
                    "text": text,
                    "metadata": meta or {},
                    "similarity": round(similarity, 4),
                }
            )
        return items

    def get_workspace_chunks(
        self,
        workspace_id: str,
        document_ids: Optional[List[str]] = None,
        limit: int = 1000,
    ) -> List[Dict[str, Any]]:
        """Fetch stored chunks for a workspace (used for BM25 hybrid retrieval)."""
        count = self.collection.count()
        if count == 0:
            return []

        if document_ids:
            where_filter: Dict[str, Any] = {
                "$and": [
                    {"workspace_id": {"$eq": workspace_id}},
                    {"document_id": {"$in": document_ids}},
                ]
            }
        else:
            where_filter = {"workspace_id": {"$eq": workspace_id}}

        results = self.collection.get(
            where=where_filter,
            limit=min(limit, count),
            include=["documents", "metadatas"],
        )
        ids = results.get("ids") or []
        docs = results.get("documents") or []
        metas = results.get("metadatas") or []

        return [
            {
                "chunk_id": cid,
                "text": text,
                "metadata": meta or {},
            }
            for cid, text, meta in zip(ids, docs, metas)
        ]

    def delete_by_document(self, document_id: str, workspace_id: str) -> None:
        self.collection.delete(
            where={
                "$and": [
                    {"workspace_id": {"$eq": workspace_id}},
                    {"document_id": {"$eq": document_id}},
                ]
            }
        )
