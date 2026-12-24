from datetime import datetime
from typing import List, Optional
from pydantic import BaseModel, Field


class ChatCreate(BaseModel):
    title: str = Field(default="New Chat", max_length=255)


class ChatRename(BaseModel):
    title: str = Field(..., min_length=1, max_length=255)


class CitationOut(BaseModel):
    source_number: int
    chunk_id: str
    document_id: str
    filename: str
    page_number: Optional[int] = None
    chunk_index: int = 0
    excerpt: str
    similarity: float = 0.0


class ChatMessageOut(BaseModel):
    id: str
    chat_id: str
    role: str
    content: str
    citations: List[CitationOut] = []
    created_at: datetime


class ChatOut(BaseModel):
    id: str
    workspace_id: str
    title: str
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class ChatDetailOut(ChatOut):
    messages: List[ChatMessageOut] = []
