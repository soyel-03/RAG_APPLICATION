from datetime import datetime
from typing import List, Optional
from pydantic import BaseModel


class DocumentOut(BaseModel):
    id: str
    workspace_id: str
    original_filename: str
    file_type: str
    file_size: int
    processing_status: str
    chunk_count: int
    page_count: Optional[int] = None
    error_message: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class DocumentStatusOut(BaseModel):
    id: str
    processing_status: str
    chunk_count: int
    page_count: Optional[int] = None
    error_message: Optional[str] = None
    updated_at: datetime

    model_config = {"from_attributes": True}


class DocumentUploadResponse(BaseModel):
    documents: List[DocumentOut]
    message: str


class DocumentSummaryOut(BaseModel):
    document_id: str
    filename: str
    short_summary: str
    detailed_summary: str
    key_points: List[str]
    important_concepts: List[str]
    conclusions: List[str]
    suggested_questions: List[str]
