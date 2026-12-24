# DocuMind AI — System Architecture

## Document Ingestion Pipeline

```mermaid
flowchart LR
    U[User Upload] --> API[FastAPI /api/documents/upload]
    API --> VAL[File & Magic-Byte Validation]
    VAL --> EXT[Text Extraction: PyMuPDF / python-docx / TXT]
    EXT -->|Sparse PDF or Image| OCR[Tesseract OCR]
    EXT --> CHK[Boundary-Aware Chunking]
    OCR --> CHK
    CHK --> EMB[Gemini Embedding Model]
    EMB --> VDB[(ChromaDB Persistent Store)]
    API --> SQL[(SQLite Metadata Store)]
```

## Question-Answering (RAG) Pipeline

```mermaid
flowchart LR
    Q[User Question] --> CTX[Follow-up Contextualization]
    CTX --> QEMB[Gemini Query Embedding]
    QEMB --> RET[ChromaDB Similarity Search + Workspace Filter]
    RET --> RANK[Deduplication & Relevance Thresholding]
    RANK -->|No Relevant Chunks| FB[Fallback Response]
    RANK -->|Relevant Passages| LLM[Gemini LLM + Grounded System Prompt]
    LLM --> ANS[Answer + Verifiable Source Citations]
```

## Data Separation

- **SQLite (`documind.db`)**: Stores `workspaces`, `documents`, `chat_sessions`, and `chat_messages` (including serialized citation metadata). Designed with SQLAlchemy so PostgreSQL can be substituted via `DATABASE_URL`.
- **ChromaDB (`storage/chroma/`)**: Stores chunk text, vector embeddings, and metadata (`document_id`, `workspace_id`, `filename`, `page_number`, `chunk_index`).
- **Local Disk (`storage/uploads/`)**: Stores original uploaded files for reprocessing and summarization.
