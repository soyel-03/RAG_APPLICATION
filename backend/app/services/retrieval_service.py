import re
from typing import Any, Dict, List, Optional

from app.config import get_settings
from app.services.embedding_service import EmbeddingService
from app.services.vector_store import VectorStoreService


class RetrievalService:
    """Retrieves and ranks relevant document chunks from ChromaDB."""

    def __init__(self, embedding_service: EmbeddingService, vector_store: VectorStoreService):
        self.settings = get_settings()
        self.embedding_service = embedding_service
        self.vector_store = vector_store

    def retrieve(
        self,
        query: str,
        workspace_id: str,
        top_k: Optional[int] = None,
        score_threshold: Optional[float] = None,
        document_ids: Optional[List[str]] = None,
    ) -> List[Dict[str, Any]]:
        k = top_k or self.settings.RETRIEVAL_TOP_K
        threshold = score_threshold if score_threshold is not None else self.settings.RETRIEVAL_SCORE_THRESHOLD

        query_embedding = self.embedding_service.embed_query(query)
        candidates = self.vector_store.query(
            query_embedding=query_embedding,
            workspace_id=workspace_id,
            top_k=k * 2,
            document_ids=document_ids,
        )

        # Deduplicate by normalized text and filter by relevance threshold
        seen_texts = set()
        query_terms = set(re.findall(r"\b\w{3,}\b", query.lower()))
        filtered: List[Dict[str, Any]] = []

        for item in candidates:
            sim = item["similarity"]
            if sim < threshold:
                continue
            norm = item["text"].strip().lower()
            if norm in seen_texts:
                continue
            seen_texts.add(norm)

            # Light keyword overlap boost for hybrid ranking
            chunk_terms = set(re.findall(r"\b\w{3,}\b", norm))
            overlap = len(query_terms & chunk_terms) / max(1, len(query_terms))
            item["rank_score"] = round(sim * 0.85 + overlap * 0.15, 4)
            filtered.append(item)

        filtered.sort(key=lambda x: x["rank_score"], reverse=True)
        return filtered[:k]
