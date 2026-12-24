from typing import Any, Dict, List, Optional

from app.services.llm_service import FALLBACK_RESPONSE, LLMService
from app.services.retrieval_service import RetrievalService


class RAGService:
    """End-to-end Retrieval-Augmented Generation pipeline."""

    def __init__(self, retrieval_service: RetrievalService, llm_service: LLMService):
        self.retrieval_service = retrieval_service
        self.llm_service = llm_service

    def answer_question(
        self,
        question: str,
        workspace_id: str,
        history: List[Dict[str, str]],
        document_ids: Optional[List[str]] = None,
        answer_style: str = "detailed",
    ) -> Dict[str, Any]:
        # 1. Contextualize follow-up questions
        search_query = self.llm_service.contextualize_query(question, history)

        # 2. Retrieve relevant chunks from ChromaDB
        passages = self.retrieval_service.retrieve(
            query=search_query,
            workspace_id=workspace_id,
            document_ids=document_ids,
        )

        # 3. If nothing relevant is retrieved, return fallback without fabricating citations
        if not passages:
            return {
                "answer": FALLBACK_RESPONSE,
                "citations": [],
                "search_query": search_query,
            }

        # 4. Generate grounded answer via Gemini
        answer = self.llm_service.generate_grounded_answer(
            question=question,
            context_passages=passages,
            history=history,
            answer_style=answer_style,
        )

        # 5. Build genuine citations from retrieved chunks (omit if fallback was triggered)
        citations = []
        if FALLBACK_RESPONSE.lower() not in answer.lower():
            for idx, p in enumerate(passages, start=1):
                meta = p.get("metadata", {})
                citations.append(
                    {
                        "source_number": idx,
                        "chunk_id": p["chunk_id"],
                        "document_id": meta.get("document_id", ""),
                        "filename": meta.get("filename", "Unknown"),
                        "page_number": meta.get("page_number"),
                        "chunk_index": meta.get("chunk_index", 0),
                        "excerpt": p["text"][:450] + ("..." if len(p["text"]) > 450 else ""),
                        "similarity": p.get("similarity", 0.0),
                    }
                )

        return {
            "answer": answer,
            "citations": citations,
            "search_query": search_query,
        }
