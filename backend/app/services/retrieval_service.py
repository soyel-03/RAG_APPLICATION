import re
from typing import Any, Dict, List, Optional

from app.config import get_settings
from app.services.bm25_cache import bm25_cache, tokenize
from app.services.embedding_service import EmbeddingService
from app.services.vector_store import VectorStoreService


class RetrievalService:
    """
    Hybrid retrieval combining ChromaDB semantic search, a cached/incremental
    workspace-isolated BM25 index, and relevance reranking.
    """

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
        threshold = (
            score_threshold
            if score_threshold is not None
            else self.settings.RETRIEVAL_SCORE_THRESHOLD
        )
        alpha = self.settings.RETRIEVAL_HYBRID_ALPHA

        # 1. Semantic vector search
        query_embedding = self.embedding_service.embed_query(query)
        semantic_hits = self.vector_store.query(
            query_embedding=query_embedding,
            workspace_id=workspace_id,
            top_k=k * 3,
            document_ids=document_ids,
        )

        merged: Dict[str, Dict[str, Any]] = {}
        for hit in semantic_hits:
            cid = hit["chunk_id"]
            merged[cid] = {
                "chunk_id": cid,
                "text": hit["text"],
                "metadata": hit.get("metadata", {}),
                "similarity": float(hit.get("similarity", 0.0)),
                "bm25_score": 0.0,
            }

        # 2. Cached BM25 lexical search (no per-query index rebuild)
        query_tokens = tokenize(query)
        if query_tokens and hasattr(self.vector_store, "get_workspace_chunks"):
            workspace_chunks, bm25 = bm25_cache.get_or_build(
                workspace_id,
                lambda: self.vector_store.get_workspace_chunks(
                    workspace_id=workspace_id,
                    limit=1000,
                ),
            )

            if workspace_chunks and bm25 is not None:
                allowed_docs = set(document_ids) if document_ids else None
                raw_scores = bm25.get_scores(query_tokens)
                max_bm25 = max(raw_scores) if len(raw_scores) > 0 else 0.0

                if max_bm25 > 0:
                    scored_pairs = []
                    for chunk, score in zip(workspace_chunks, raw_scores):
                        if score <= 0:
                            continue
                        if allowed_docs and chunk.get("metadata", {}).get("document_id") not in allowed_docs:
                            continue
                        scored_pairs.append((chunk, score))

                    scored_pairs.sort(key=lambda pair: pair[1], reverse=True)
                    for chunk, score in scored_pairs[: k * 3]:
                        norm_bm25 = float(score) / float(max_bm25)
                        cid = chunk["chunk_id"]
                        if cid in merged:
                            merged[cid]["bm25_score"] = round(norm_bm25, 4)
                        else:
                            merged[cid] = {
                                "chunk_id": cid,
                                "text": chunk["text"],
                                "metadata": chunk.get("metadata", {}),
                                "similarity": 0.0,
                                "bm25_score": round(norm_bm25, 4),
                            }
                else:
                    # Fallback for tiny corpora (1-2 chunks where BM25 IDF is 0)
                    q_set = set(query_tokens)
                    for chunk in workspace_chunks:
                        if allowed_docs and chunk.get("metadata", {}).get("document_id") not in allowed_docs:
                            continue
                        c_tokens = set(tokenize(chunk["text"]))
                        overlap = len(q_set & c_tokens) / len(q_set)
                        if overlap <= 0:
                            continue
                        cid = chunk["chunk_id"]
                        if cid in merged:
                            merged[cid]["bm25_score"] = round(overlap, 4)
                        else:
                            merged[cid] = {
                                "chunk_id": cid,
                                "text": chunk["text"],
                                "metadata": chunk.get("metadata", {}),
                                "similarity": 0.0,
                                "bm25_score": round(overlap, 4),
                            }

        # 3. Combine scores, filter by threshold, deduplicate, and optionally rerank
        query_terms = set(t for t in query_tokens if len(t) >= 3)
        query_lower = query.lower().strip()
        seen_norms: set[str] = set()
        candidates: List[Dict[str, Any]] = []

        for item in merged.values():
            sem = item["similarity"]
            bm25_norm = item["bm25_score"]
            hybrid_score = alpha * sem + (1.0 - alpha) * bm25_norm

            if max(sem, hybrid_score) < threshold:
                continue

            norm_text = re.sub(r"\s+", " ", item["text"].strip().lower())
            if norm_text in seen_norms:
                continue
            seen_norms.add(norm_text)

            rank_score = hybrid_score
            if self.settings.RETRIEVAL_ENABLE_RERANKING and query_terms:
                chunk_terms = set(tokenize(norm_text))
                coverage = len(query_terms & chunk_terms) / len(query_terms)
                exact_phrase_bonus = 0.08 if query_lower and query_lower in norm_text else 0.0
                rank_score = 0.80 * hybrid_score + 0.20 * coverage + exact_phrase_bonus

            item["rank_score"] = round(rank_score, 4)
            candidates.append(item)

        candidates.sort(key=lambda x: x["rank_score"], reverse=True)
        return candidates[:k]
