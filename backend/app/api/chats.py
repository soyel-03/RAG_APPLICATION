import json
from typing import List

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database.connection import get_db
from app.database.repository import ChatRepository
from app.schemas.chat import ChatCreate, ChatDetailOut, ChatMessageOut, ChatOut, ChatRename, CitationOut

router = APIRouter(prefix="/api/chats", tags=["Chats"])


@router.post("", response_model=ChatOut)
def create_chat(payload: ChatCreate, db: Session = Depends(get_db)):
    settings = get_settings()
    repo = ChatRepository(db)
    chat = repo.create_chat(settings.DEFAULT_WORKSPACE_ID, title=payload.title)
    return ChatOut.model_validate(chat)


@router.get("", response_model=List[ChatOut])
def list_chats(db: Session = Depends(get_db)):
    settings = get_settings()
    repo = ChatRepository(db)
    chats = repo.list_chats(settings.DEFAULT_WORKSPACE_ID)
    return [ChatOut.model_validate(c) for c in chats]


@router.get("/{chat_id}", response_model=ChatDetailOut)
def get_chat(chat_id: str, db: Session = Depends(get_db)):
    settings = get_settings()
    repo = ChatRepository(db)
    chat = repo.get_chat(chat_id, settings.DEFAULT_WORKSPACE_ID)
    if not chat:
        raise HTTPException(status_code=404, detail="Chat not found.")

    messages_out: List[ChatMessageOut] = []
    for m in chat.messages:
        citations = []
        if m.citations_json:
            try:
                raw_cites = json.loads(m.citations_json)
                citations = [CitationOut(**c) for c in raw_cites]
            except Exception:
                citations = []
        messages_out.append(
            ChatMessageOut(
                id=m.id,
                chat_id=m.chat_id,
                role=m.role,
                content=m.content,
                citations=citations,
                created_at=m.created_at,
            )
        )

    return ChatDetailOut(
        id=chat.id,
        workspace_id=chat.workspace_id,
        title=chat.title,
        created_at=chat.created_at,
        updated_at=chat.updated_at,
        messages=messages_out,
    )


@router.patch("/{chat_id}", response_model=ChatOut)
def rename_chat(chat_id: str, payload: ChatRename, db: Session = Depends(get_db)):
    settings = get_settings()
    repo = ChatRepository(db)
    chat = repo.rename_chat(chat_id, settings.DEFAULT_WORKSPACE_ID, payload.title)
    if not chat:
        raise HTTPException(status_code=404, detail="Chat not found.")
    return ChatOut.model_validate(chat)


@router.delete("/{chat_id}")
def delete_chat(chat_id: str, db: Session = Depends(get_db)):
    settings = get_settings()
    repo = ChatRepository(db)
    deleted = repo.delete_chat(chat_id, settings.DEFAULT_WORKSPACE_ID)
    if not deleted:
        raise HTTPException(status_code=404, detail="Chat not found.")
    return {"deleted": True, "chat_id": chat_id}
