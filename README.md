# DocuMind AI

**Upload. Understand. Ask. Discover.**

DocuMind AI is a full-stack Retrieval-Augmented Generation (RAG) application that lets users upload documents (PDF, DOCX, TXT, Markdown, PNG, JPG), index them into a persistent ChromaDB vector database using Google Gemini embeddings, and ask natural-language questions answered with verifiable source citations.

## Features

- **Multi-format Document Ingestion**: PDF (PyMuPDF), DOCX (python-docx), TXT/MD, and scanned PDFs/images via Tesseract OCR.
- **Boundary-Aware Chunking**: Configurable chunk size and overlap preferring paragraph and sentence boundaries.
- **Genuine RAG Pipeline**: Query contextualization, Gemini embeddings, ChromaDB cosine similarity search, workspace & document filtering, relevance thresholding, and grounded Gemini generation.
- **Verifiable Source Citations**: Every citation maps to an actual retrieved chunk with filename, page number (if available), chunk index, and excerpt.
- **Document Summarisation**: Short/detailed summaries, key points, concepts, conclusions, and suggested questions (with map-reduce for large documents).
- **Modern SaaS UI**: Next.js App Router, Tailwind CSS, dark/light themes, collapsible source panel, chat history, and markdown rendering.

## Setup & Running Locally

### 1. Backend (FastAPI)

```powershell
cd documind-ai/backend
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
# Edit .env and add your GEMINI_API_KEY from https://aistudio.google.com/apikey
uvicorn main:app --reload --port 8000
```

Swagger API docs will be available at `http://localhost:8000/docs`.

### 2. Frontend (Next.js)

```powershell
cd documind-ai/frontend
copy .env.example .env.local
npm install
npm run dev
```

Open `http://localhost:3000` in your browser.

## Running Tests

### Backend

```powershell
cd documind-ai/backend
.\.venv\Scripts\pytest.exe -v
```

### Frontend

```powershell
cd documind-ai/frontend
npm run typecheck
npm run lint
npm run build
```

## Deployment

- **Frontend (Vercel)**: Deploy `documind-ai/frontend` with `NEXT_PUBLIC_API_URL` pointing to your backend URL.
- **Backend (Render)**: Deploy `documind-ai/backend` using the provided `Dockerfile` and attach a **Persistent Disk** mounted at `/app/storage` so SQLite, uploaded files, and ChromaDB vectors survive redeployments. For multi-instance scaling, switch `DATABASE_URL` to PostgreSQL.
