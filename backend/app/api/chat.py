import asyncio
import json

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database.connection import get_db
from app.database.repository import ChatRepository, DocumentRepository
from app.schemas.chat import CitationOut
from app.schemas.message import ChatQuestionRequest, ChatQuestionResponse
from app.services.embedding_service import EmbeddingService
from app.services.llm_service import LLMService
from app.services.rag_service import RAGService
from app.services.retrieval_service import RetrievalService
from app.services.vector_store import VectorStoreService
from app.services.workspace_service import WorkspaceContext, get_workspace_context
from app.utils.logging import get_logger

logger = get_logger(__name__)
router = APIRouter(prefix="/api/chat", tags=["RAG Chat"])


@router.post("", response_model=ChatQuestionResponse)
async def ask_question(
    payload: ChatQuestionRequest,
    ctx: WorkspaceContext = Depends(get_workspace_context),
    db: Session = Depends(get_db),
):
    settings = get_settings()
    chat_repo = ChatRepository(db)
    doc_repo = DocumentRepository(db)
    workspace_id = ctx.workspace_id

    # Verify any requested document_ids belong to this authenticated user's workspace
    if payload.document_ids:
        for doc_id in payload.document_ids:
            if not doc_repo.get(doc_id, workspace_id):
                raise HTTPException(
                    status_code=404,
                    detail="One or more selected documents were not found in your workspace.",
                )

    if payload.chat_id:
        chat = chat_repo.get_chat(payload.chat_id, workspace_id)
        if not chat:
            raise HTTPException(status_code=404, detail="Chat session not found.")
    else:
        title = payload.question[:60] + ("..." if len(payload.question) > 60 else "")
        chat = chat_repo.create_chat(workspace_id, title=title)

    recent_msgs = chat_repo.get_recent_messages(chat.id, limit=6)
    history = [{"role": m.role, "content": m.content} for m in recent_msgs]

    user_msg = chat_repo.add_message(chat.id, role="user", content=payload.question)

    rag = RAGService(
        retrieval_service=RetrievalService(EmbeddingService(), VectorStoreService()),
        llm_service=LLMService(),
    )

    try:
        result = await asyncio.wait_for(
            asyncio.to_thread(
                rag.answer_question,
                question=payload.question,
                workspace_id=workspace_id,
                history=history,
                document_ids=payload.document_ids,
                answer_style=payload.answer_style,
            ),
            timeout=float(settings.GEMINI_TIMEOUT_SECONDS),
        )
    except asyncio.TimeoutError as exc:
        logger.warning("RAG request timed out for chat %s", chat.id)
        raise HTTPException(
            status_code=504,
            detail="The AI response took too long. Please try again.",
        ) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("RAG pipeline error for chat %s: %s", chat.id, exc)
        raise HTTPException(
            status_code=500,
            detail="Unable to generate an answer right now. Please try again shortly.",
        ) from exc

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
