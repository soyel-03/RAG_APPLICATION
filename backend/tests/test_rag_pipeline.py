from pathlib import Path
from unittest.mock import MagicMock, patch
import fitz
from docx import Document as DocxDocument
from fastapi.testclient import TestClient

from app.services.chunking_service import chunk_pages
from app.services.document_processor import ExtractedPage, extract_document_pages
from app.services.llm_service import FALLBACK_RESPONSE
from app.services.rag_service import RAGService
from app.services.retrieval_service import RetrievalService
from app.services.vector_store import VectorStoreService
from app.utils.file_validation import sanitize_filename, validate_file_content
from main import app


def test_file_validation_and_sanitization():
    assert sanitize_filename("../../etc/passwd") == "passwd"
    name, ftype = validate_file_content("notes.txt", b"Hello DocuMind", 1024 * 1024)
    assert name == "notes.txt"
    assert ftype == "txt"

    try:
        validate_file_content("bad.exe", b"MZ...", 1024 * 1024)
        assert False, "Expected ValueError for unsupported extension"
    except ValueError:
        pass

    try:
        validate_file_content("fake.pdf", b"NOTAPDF", 1024 * 1024)
        assert False, "Expected ValueError for invalid PDF magic bytes"
    except ValueError:
        pass


def test_pdf_docx_txt_extraction(tmp_path: Path):
    # TXT
    txt_file = tmp_path / "sample.txt"
    txt_file.write_text("DocuMind AI is a RAG system.\n\nIt uses ChromaDB and Gemini.", encoding="utf-8")
    txt_pages = extract_document_pages(str(txt_file), "txt")
    assert len(txt_pages) == 1
    assert "ChromaDB" in txt_pages[0].text

    # PDF
    pdf_file = tmp_path / "sample.pdf"
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), "PyMuPDF extracts text from PDF pages with page numbers preserved.")
    doc.save(str(pdf_file))
    doc.close()
    pdf_pages = extract_document_pages(str(pdf_file), "pdf")
    assert len(pdf_pages) == 1
    assert pdf_pages[0].page_number == 1
    assert "PyMuPDF" in pdf_pages[0].text

    # DOCX
    docx_file = tmp_path / "sample.docx"
    d = DocxDocument()
    d.add_paragraph("DOCX extraction preserves paragraphs cleanly.")
    d.save(str(docx_file))
    docx_pages = extract_document_pages(str(docx_file), "docx")
    assert len(docx_pages) == 1
    assert "DOCX extraction" in docx_pages[0].text


def test_chunking_preserves_metadata():
    pages = [ExtractedPage(text="First paragraph.\n\nSecond paragraph with more details.", page_number=2)]
    chunks = chunk_pages(pages, document_id="doc-123", filename="test.pdf", chunk_size=35, chunk_overlap=10)
    assert len(chunks) >= 2
    assert all(c.document_id == "doc-123" for c in chunks)
    assert all(c.filename == "test.pdf" for c in chunks)
    assert all(c.page_number == 2 for c in chunks)


def test_chromadb_insert_retrieve_workspace_isolation_and_delete(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("CHROMA_PERSIST_DIRECTORY", str(tmp_path / "chroma"))
    from app.config import get_settings
    get_settings.cache_clear()

    store = VectorStoreService()
    pages = [ExtractedPage(text="Quantum computing uses qubits for superposition.", page_number=1)]
    chunks = chunk_pages(pages, document_id="doc-1", filename="quantum.pdf")
    embeddings = [[0.9, 0.1, 0.0, 0.0]]

    inserted = store.upsert_chunks(chunks, embeddings, workspace_id="ws-a")
    assert inserted == 1

    # Query in ws-a succeeds
    hits = store.query([0.9, 0.1, 0.0, 0.0], workspace_id="ws-a", top_k=3)
    assert len(hits) == 1
    assert hits[0]["metadata"]["filename"] == "quantum.pdf"

    # Query in ws-b is isolated
    hits_b = store.query([0.9, 0.1, 0.0, 0.0], workspace_id="ws-b", top_k=3)
    assert len(hits_b) == 0

    # Delete document
    store.delete_by_document("doc-1", workspace_id="ws-a")
    hits_after = store.query([0.9, 0.1, 0.0, 0.0], workspace_id="ws-a", top_k=3)
    assert len(hits_after) == 0


def test_rag_pipeline_grounded_and_fallback():
    mock_embed = MagicMock()
    mock_embed.embed_query.return_value = [1.0, 0.0, 0.0]

    mock_store = MagicMock()
    mock_store.query.return_value = [
        {
            "chunk_id": "doc-1_chunk_0",
            "text": "DocuMind AI uses ChromaDB for persistent vector storage.",
            "metadata": {"document_id": "doc-1", "filename": "arch.md", "chunk_index": 0},
            "similarity": 0.92,
        }
    ]

    mock_llm = MagicMock()
    mock_llm.contextualize_query.return_value = "What vector DB does DocuMind use?"
    mock_llm.generate_grounded_answer.return_value = "DocuMind AI uses ChromaDB [Source 1]."

    rag = RAGService(RetrievalService(mock_embed, mock_store), mock_llm)
    res = rag.answer_question("What vector DB does DocuMind use?", "ws-1", [])
    assert "ChromaDB" in res["answer"]
    assert len(res["citations"]) == 1
    assert res["citations"][0]["filename"] == "arch.md"

    # Unsupported question -> fallback with 0 citations
    mock_store.query.return_value = []
    res_empty = rag.answer_question("What is the capital of Mars?", "ws-1", [])
    assert res_empty["answer"] == FALLBACK_RESPONSE
    assert res_empty["citations"] == []


def test_api_health_and_chat_crud():
    with TestClient(app) as client:
        r = client.get("/health")
        assert r.status_code == 200
        assert r.json()["status"] == "ok"

        c = client.post("/api/chats", json={"title": "Test Session"})
        assert c.status_code == 200
        chat_id = c.json()["id"]

        listed = client.get("/api/chats")
        assert any(item["id"] == chat_id for item in listed.json())

        renamed = client.patch(f"/api/chats/{chat_id}", json={"title": "Renamed Session"})
        assert renamed.status_code == 200
        assert renamed.json()["title"] == "Renamed Session"

        deleted = client.delete(f"/api/chats/{chat_id}")
        assert deleted.status_code == 200


def test_embedding_service_fails_fast_without_api_key(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "")
    from app.config import get_settings
    from app.services.embedding_service import EmbeddingService
    get_settings.cache_clear()

    service = EmbeddingService()
    try:
        service.embed_texts(["test chunk"])
        assert False, "Expected ValueError when GEMINI_API_KEY is missing"
    except ValueError as exc:
        assert "GEMINI_API_KEY is not configured" in str(exc)
        assert "3 attempts" not in str(exc)
