# DocuMind AI

**Upload. Understand. Ask. Discover.**

DocuMind AI is a full-stack Retrieval-Augmented Generation (RAG) application that lets users open the app immediately without login, upload documents (PDF, DOCX, TXT, Markdown, PNG, JPG) into isolated per-visitor workspaces, index them into ChromaDB using Google Gemini embeddings, and ask natural-language questions through a clean, answer-focused chat interface.

## Features

- **Instant Anonymous Workspaces**: No login or signup required; each visitor's browser receives an isolated workspace ID (`X-Workspace-ID`) with strict per-workspace data isolation across SQLite/PostgreSQL, ChromaDB, BM25 snapshots, and uploaded files.
- **Multi-format Document Ingestion**: PDF (PyMuPDF), DOCX (python-docx), TXT/MD, and scanned PDFs/images via Tesseract OCR.
- **Durable Background Worker Queue**: DB-backed `ingestion_jobs` queue with atomic job claiming, lease renewal heartbeats, crash recovery, bounded retries, and support for either `embedded` mode or a standalone worker (`python worker.py` with `WORKER_MODE=external`).
- **Hybrid RAG Retrieval**: Combines ChromaDB cosine similarity search with a persistent, incrementally updated workspace BM25 lexical index and relevance reranking.
- **Clean Answer-Focused Chat UI**: Next.js App Router, Tailwind CSS, dark/light themes, Markdown + KaTeX math/chemical formula rendering, answer styles (`detailed`, `concise`, `academic`, `step-by-step`), and persistent chat history.
- **Document Summarisation**: Short/detailed summaries, key points, concepts, conclusions, and suggested questions (with map-reduce for large documents).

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

*(Optional)* To run the standalone ingestion worker separately, set `WORKER_MODE=external` in `backend/.env` and run:

```powershell
python worker.py
```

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

- **Frontend (Vercel)**: Deploy `documind-ai/frontend` with `NEXT_PUBLIC_API_URL` pointing to your Render backend URL.
- **Backend (Render)**: Deploy `documind-ai/backend` using `Dockerfile` with `ENVIRONMENT=production`, `GEMINI_API_KEY`, `CORS_ORIGINS`, and either:
  - A **Persistent Disk** mounted at `/app/storage` (`CHROMA_PERSIST_DIRECTORY=/app/storage/chroma`, `UPLOAD_DIRECTORY=/app/storage/uploads`, `DATABASE_URL=sqlite:////app/storage/documind.db`), or
  - Managed **PostgreSQL** via `DATABASE_URL` plus `/app/storage` for uploads/ChromaDB/BM25 snapshots.
  - For separate API + worker scaling on a shared `/app/storage` disk + Postgres, set `WORKER_MODE=external` on the web service and run `python worker.py` on a Render Background Worker.
