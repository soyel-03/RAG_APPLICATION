from typing import List, Literal, Optional
from pydantic import BaseModel, Field

from app.schemas.chat import CitationOut


class ChatQuestionRequest(BaseModel):
    chat_id: Optional[str] = None
    question: str = Field(..., min_length=1, max_length=4000)
    document_ids: Optional[List[str]] = None
    answer_style: Literal["detailed", "concise", "academic", "step-by-step"] = "detailed"


class ChatQuestionResponse(BaseModel):
    chat_id: str
    user_message_id: str
    assistant_message_id: str
    answer: str
    citations: List[CitationOut] = []
    search_query: str
