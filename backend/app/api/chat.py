import json
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database.connection import get_db
from app.database.repository import ChatRepository
from app.schemas.chat import CitationOut
from app.schemas.message import ChatQuestionRequest, ChatQuestionResponse
from app.services.embedding_service import EmbeddingService
from app.services.llm_service import LLMService
from app.services.rag_service import RAGService
from app.services.retrieval_service import RetrievalService
from app.services.vector_store import VectorStoreService

router = APIRouter(prefix="/api/chat", tags=["RAG Chat"])


@router.post("", response_model=ChatQuestionResponse)
def ask_question(payload: ChatQuestionRequest, db: Session = Depends(get_db)):
    settings = get_settings()
    chat_repo = ChatRepository(db)

    if payload.chat_id:
        chat = chat_repo.get_chat(payload.chat_id, settings.DEFAULT_WORKSPACE_ID)
        if not chat:
            raise HTTPException(status_code=404, detail="Chat session not found.")
    else:
        title = payload.question[:60] + ("..." if len(payload.question) > 60 else "")
        chat = chat_repo.create_chat(settings.DEFAULT_WORKSPACE_ID, title=title)

    recent_msgs = chat_repo.get_recent_messages(chat.id, limit=6)
    history = [{"role": m.role, "content": m.content} for m in recent_msgs]

    user_msg = chat_repo.add_message(chat.id, role="user", content=payload.question)

    try:
        rag = RAGService(
            retrieval_service=RetrievalService(EmbeddingService(), VectorStoreService()),
            llm_service=LLMService(),
        )
        result = rag.answer_question(
            question=payload.question,
            workspace_id=settings.DEFAULT_WORKSPACE_ID,
            history=history,
            document_ids=payload.document_ids,
            answer_style=payload.answer_style,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"RAG pipeline error: {exc}") from exc

    citations_data = result.get("citations", [])
    assistant_msg = chat_repo.add_message(
        chat.id,
        role="assistant",
        content=result["answer"],
        citations_json=json.dumps(citations_data),
    )

    return ChatQuestionResponse(
        chat_id=chat.id,
        user_message_id=user_msg.id,
        assistant_message_id=assistant_msg.id,
        answer=result["answer"],
        citations=[CitationOut(**c) for c in citations_data],
        search_query=result["search_query"],
    )
