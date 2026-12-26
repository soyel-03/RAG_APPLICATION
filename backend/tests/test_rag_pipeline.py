from pathlib import Path
from unittest.mock import MagicMock, patch
import uuid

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


def _register_user(client: TestClient, prefix: str) -> tuple[str, dict]:
    email = f"{prefix}_{uuid.uuid4().hex[:8]}@example.com"
    res = client.post(
        "/api/auth/register",
        json={"email": email, "full_name": f"User {prefix}", "password": "Password123!"},
    )
    assert res.status_code == 201, res.text
    token = res.json()["access_token"]
    return token, {"Authorization": f"Bearer {token}"}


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
    txt_file = tmp_path / "sample.txt"
    txt_file.write_text("DocuMind AI is a RAG system.\n\nIt uses ChromaDB and Gemini.", encoding="utf-8")
    txt_pages = extract_document_pages(str(txt_file), "txt")
    assert len(txt_pages) == 1
    assert "ChromaDB" in txt_pages[0].text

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

    hits = store.query([0.9, 0.1, 0.0, 0.0], workspace_id="ws-a", top_k=3)
    assert len(hits) == 1
    assert hits[0]["metadata"]["filename"] == "quantum.pdf"

    # Cross-workspace isolation
    hits_b = store.query([0.9, 0.1, 0.0, 0.0], workspace_id="ws-b", top_k=3)
    assert len(hits_b) == 0

    store.delete_by_document("doc-1", workspace_id="ws-a")
    hits_after = store.query([0.9, 0.1, 0.0, 0.0], workspace_id="ws-a", top_k=3)
    assert len(hits_after) == 0


def test_hybrid_bm25_and_semantic_rag_pipeline():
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
    mock_store.get_workspace_chunks.return_value = [
        {
            "chunk_id": "doc-1_chunk_0",
            "text": "DocuMind AI uses ChromaDB for persistent vector storage.",
            "metadata": {"document_id": "doc-1", "filename": "arch.md", "chunk_index": 0},
        },
        {
            "chunk_id": "doc-2_chunk_0",
            "text": "The XYZ987 protocol defines offline retry limits.",
            "metadata": {"document_id": "doc-2", "filename": "protocol.txt", "chunk_index": 0},
        },
    ]

    mock_llm = MagicMock()
    mock_llm.contextualize_query.return_value = "What vector DB does DocuMind use?"
    mock_llm.generate_grounded_answer.return_value = "DocuMind AI uses ChromaDB [Source 1]."

    rag = RAGService(RetrievalService(mock_embed, mock_store), mock_llm)
    res = rag.answer_question("What vector DB does DocuMind use?", "ws-1", [])
    assert "ChromaDB" in res["answer"]
    assert len(res["citations"]) == 1
    assert res["citations"][0]["filename"] == "arch.md"

    # Exact BM25 keyword match even when semantic similarity is 0
    mock_store.query.return_value = []
    bm25_hits = RetrievalService(mock_embed, mock_store).retrieve("XYZ987 protocol", "ws-1")
    assert len(bm25_hits) == 1
    assert bm25_hits[0]["chunk_id"] == "doc-2_chunk_0"

    # Unsupported question -> fallback with 0 citations
    mock_store.get_workspace_chunks.return_value = []
    res_empty = rag.answer_question("What is the capital of Mars?", "ws-1", [])
    assert res_empty["answer"] == FALLBACK_RESPONSE
    assert res_empty["citations"] == []


def test_auth_and_cross_user_isolation(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("CHROMA_PERSIST_DIRECTORY", str(tmp_path / "chroma_auth"))
    monkeypatch.setenv("UPLOAD_DIRECTORY", str(tmp_path / "uploads_auth"))
    from app.config import get_settings
    get_settings.cache_clear()

    with TestClient(app) as client:
        # Unauthenticated requests must fail with 401
        assert client.get("/api/documents").status_code == 401
        assert client.get("/api/chats").status_code == 401
        assert client.post("/api/chat", json={"question": "hi"}).status_code == 401

        _, headers_a = _register_user(client, "alice")
        _, headers_b = _register_user(client, "bob")

        # User A creates a chat
        c = client.post("/api/chats", json={"title": "Alice Private Chat"}, headers=headers_a)
        assert c.status_code == 200
        chat_id = c.json()["id"]

        # User B cannot read, rename, or delete User A's chat
        assert client.get(f"/api/chats/{chat_id}", headers=headers_b).status_code == 404
        assert client.patch(f"/api/chats/{chat_id}", json={"title": "Hacked"}, headers=headers_b).status_code == 404
        assert client.delete(f"/api/chats/{chat_id}", headers=headers_b).status_code == 404

        # User A uploads a document (mock embedding so no external Gemini call needed)
        import time
        with patch("app.services.job_queue.EmbeddingService.embed_texts", return_value=[[0.1, 0.2, 0.3]]):
            up = client.post(
                "/api/documents/upload",
                files={"files": ("alice_secret.txt", b"Alice confidential notes about Project Orion.", "text/plain")},
                headers=headers_a,
            )
            assert up.status_code == 202
            doc_id = up.json()["documents"][0]["id"]

            # Poll background worker status until completed
            for _ in range(30):
                st = client.get(f"/api/documents/{doc_id}/status", headers=headers_a)
                assert st.status_code == 200
                if st.json()["processing_status"] == "completed":
                    break
                time.sleep(0.1)
            assert st.json()["processing_status"] == "completed"

        # User B cannot see, check status, delete, or query User A's document
        assert client.get("/api/documents", headers=headers_b).json() == []
        assert client.get(f"/api/documents/{doc_id}", headers=headers_b).status_code == 404
        assert client.get(f"/api/documents/{doc_id}/status", headers=headers_b).status_code == 404
        assert client.delete(f"/api/documents/{doc_id}", headers=headers_b).status_code == 404
        assert (
            client.post(
                "/api/chat",
                json={"question": "Tell me about Project Orion", "document_ids": [doc_id]},
                headers=headers_b,
            ).status_code
            == 404
        )

        # User A can delete their own document and chat
        assert client.delete(f"/api/documents/{doc_id}", headers=headers_a).status_code == 200
        assert client.delete(f"/api/chats/{chat_id}", headers=headers_a).status_code == 200


def test_full_registration_login_persistence_and_jwt_validation():
    from app.config import Settings
    from app.database.connection import SessionLocal
    from app.database.models import User

    email = f"TestUser_{uuid.uuid4().hex[:8]}@Example.COM"
    password = "StrongPassword123!"

    with TestClient(app) as client:
        # 1. Register user
        reg = client.post(
            "/api/auth/register",
            json={"email": f"  {email}  ", "full_name": "Test User", "password": password},
        )
        assert reg.status_code == 201, reg.text
        token = reg.json()["access_token"]
        ws_id = reg.json()["user"]["workspace_id"]

        # 2. Verify DB record & hashed password
        db = SessionLocal()
        try:
            user_row = db.query(User).filter(User.email == email.lower().strip()).first()
            assert user_row is not None
            assert user_row.hashed_password != password
            assert user_row.hashed_password.startswith("$2")
        finally:
            db.close()

        # 3. Duplicate registration rejected (case-insensitive)
        dup = client.post(
            "/api/auth/register",
            json={"email": email.lower(), "full_name": "Dup", "password": password},
        )
        assert dup.status_code == 409

        # 4. Login with normalized email succeeds
        login_ok = client.post(
            "/api/auth/login",
            json={"email": f" {email.lower()} ", "password": password},
        )
        assert login_ok.status_code == 200
        assert login_ok.json()["user"]["workspace_id"] == ws_id

        # 5. Wrong password rejected
        login_bad = client.post(
            "/api/auth/login",
            json={"email": email, "password": "WrongPassword!"},
        )
        assert login_bad.status_code == 401

        # 6. Session restoration via /api/auth/me
        me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert me.status_code == 200
        assert me.json()["email"] == email.lower().strip()

        # 7. Invalid token rejected
        bad_me = client.get("/api/auth/me", headers={"Authorization": "Bearer invalid.jwt.token"})
        assert bad_me.status_code == 401

    # 8. Production config requires persistent JWT_SECRET_KEY
    prod_settings = Settings(ENVIRONMENT="production", JWT_SECRET_KEY="")
    try:
        prod_settings.validate_production_config()
        assert False, "Expected RuntimeError when JWT_SECRET_KEY is missing in production"
    except RuntimeError:
        pass


def test_atomic_job_claiming_and_expired_lease_recovery():
    from datetime import datetime, timedelta, timezone
    from app.database.connection import SessionLocal, init_db
    from app.database.models import Document, IngestionJob, User, Workspace
    from app.services.job_queue import DurableIngestionQueue

    init_db()
    q = DurableIngestionQueue()
    db = SessionLocal()
    try:
        uid = uuid.uuid4().hex[:8]
        user = User(email=f"worker_{uid}@example.com", full_name="Worker Test", hashed_password="x")
        db.add(user)
        db.flush()
        ws = Workspace(owner_id=user.id, name="Worker WS")
        db.add(ws)
        db.flush()
        doc = Document(
            workspace_id=ws.id,
            original_filename="lease.txt",
            file_type="txt",
            file_size=10,
            content_hash=uid,
            processing_status="uploaded",
            storage_path="/tmp/lease.txt",
        )
        db.add(doc)
        db.flush()
        job = IngestionJob(
            document_id=doc.id,
            workspace_id=ws.id,
            status="queued",
            attempts=0,
            max_attempts=3,
        )
        db.add(job)
        db.commit()

        # First worker claims atomically
        assert q.claim_job(db, doc.id, worker_id="worker-1") is True
        # Second worker cannot claim the same active job
        assert q.claim_job(db, doc.id, worker_id="worker-2") is False

        # Simulate crashed worker with expired lease
        job_row = db.query(IngestionJob).filter(IngestionJob.document_id == doc.id).first()
        job_row.lease_expires_at = datetime.now(timezone.utc) - timedelta(seconds=30)
        db.commit()

        # Recovery worker can now reclaim the abandoned job
        assert q.claim_job(db, doc.id, worker_id="worker-3") is True
    finally:
        db.close()


def test_bm25_cache_avoids_rebuild_and_updates_incrementally(tmp_path: Path, monkeypatch):
    from app.config import get_settings
    from app.services.bm25_cache import WorkspaceBM25Cache

    monkeypatch.setenv("BM25_DIRECTORY", str(tmp_path / "bm25_inc"))
    get_settings.cache_clear()

    cache = WorkspaceBM25Cache()
    calls = 0

    def loader():
        nonlocal calls
        calls += 1
        return [
            {
                "chunk_id": "d1_c0",
                "text": "Alpha protocol configuration details",
                "metadata": {"document_id": "d1"},
            }
        ]

    chunks1, bm25_1 = cache.get_or_build("ws-cache-1", loader)
    chunks2, bm25_2 = cache.get_or_build("ws-cache-1", loader)
    assert calls == 1  # Loader called only once; index reused on subsequent queries
    assert bm25_1 is bm25_2
    assert len(chunks1) == len(chunks2) == 1

    # Incremental document add
    cache.upsert_document_chunks(
        "ws-cache-1",
        "d2",
        [{"chunk_id": "d2_c0", "text": "Beta protocol summary", "metadata": {"document_id": "d2"}}],
    )
    chunks3, _ = cache.get_or_build("ws-cache-1", loader)
    assert len(chunks3) == 2

    # Incremental document delete
    cache.remove_document("ws-cache-1", "d1")
    chunks4, _ = cache.get_or_build("ws-cache-1", loader)
    assert len(chunks4) == 1
    assert chunks4[0]["chunk_id"] == "d2_c0"


def test_worker_lease_renewal():
    from datetime import datetime, timezone
    from app.database.connection import SessionLocal, init_db
    from app.database.models import Document, IngestionJob, User, Workspace
    from app.services.job_queue import DurableIngestionQueue

    init_db()
    q = DurableIngestionQueue()
    db = SessionLocal()
    try:
        uid = uuid.uuid4().hex[:8]
        user = User(email=f"hb_{uid}@example.com", full_name="HB Test", hashed_password="x")
        db.add(user)
        db.flush()
        ws = Workspace(owner_id=user.id, name="HB WS")
        db.add(ws)
        db.flush()
        doc = Document(
            workspace_id=ws.id,
            original_filename="hb.txt",
            file_type="txt",
            file_size=10,
            content_hash=uid,
            processing_status="uploaded",
            storage_path="/tmp/hb.txt",
        )
        db.add(doc)
        db.flush()
        job = IngestionJob(
            document_id=doc.id,
            workspace_id=ws.id,
            status="queued",
            attempts=0,
            max_attempts=3,
        )
        db.add(job)
        db.commit()

        assert q.claim_job(db, doc.id, worker_id="hb-worker") is True
        first_lease = db.query(IngestionJob).filter(IngestionJob.document_id == doc.id).first().lease_expires_at
        assert first_lease is not None

        # Wrong worker cannot renew
        assert q.renew_lease(db, doc.id, worker_id="other-worker") is False
        # Owning worker renews lease
        assert q.renew_lease(db, doc.id, worker_id="hb-worker") is True
        renewed_lease = db.query(IngestionJob).filter(IngestionJob.document_id == doc.id).first().lease_expires_at
        assert renewed_lease >= first_lease
    finally:
        db.close()


def test_bm25_disk_persistence_recovery_and_benchmark(tmp_path: Path, monkeypatch):
    import time
    from rank_bm25 import BM25Okapi
    from app.config import get_settings
    from app.services.bm25_cache import WorkspaceBM25Cache, tokenize

    monkeypatch.setenv("CHROMA_PERSIST_DIRECTORY", str(tmp_path / "chroma"))
    monkeypatch.setenv("UPLOAD_DIRECTORY", str(tmp_path / "uploads"))
    monkeypatch.setenv("BM25_DIRECTORY", str(tmp_path / "bm25_bench"))
    get_settings.cache_clear()

    corpus = [
        {
            "chunk_id": f"doc_{i}_chunk_{j}",
            "text": f"Document {i} section {j} describes quantum entanglement, thermodynamics, and polymer chemistry.",
            "metadata": {"document_id": f"doc_{i}"},
        }
        for i in range(40)
        for j in range(5)
    ]

    # Measure cold rebuild vs cached BM25 query latency
    t0 = time.perf_counter()
    _ = BM25Okapi([tokenize(c["text"]) for c in corpus]).get_scores(tokenize("polymer chemistry"))
    cold_ms = (time.perf_counter() - t0) * 1000.0

    cache1 = WorkspaceBM25Cache()
    calls = 0

    def loader():
        nonlocal calls
        calls += 1
        return corpus

    cache1.get_or_build("ws-bench", loader)
    assert calls == 1

    # Simulate process restart with a fresh cache instance -> recovers from disk without calling loader
    cache2 = WorkspaceBM25Cache()
    chunks_rec, bm25_rec = cache2.get_or_build("ws-bench", loader)
    assert calls == 1
    assert len(chunks_rec) == len(corpus)
    assert bm25_rec is not None

    t1 = time.perf_counter()
    _ = bm25_rec.get_scores(tokenize("polymer chemistry"))
    cached_ms = (time.perf_counter() - t1) * 1000.0
    assert cached_ms <= cold_ms or cached_ms < 5.0


def test_observability_request_id_and_worker_health():
    with TestClient(app) as client:
        r = client.get("/health/worker")
        assert r.status_code == 200
        assert "X-Request-ID" in r.headers
        body = r.json()
        assert body["status"] == "ok"
        assert "queue" in body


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
