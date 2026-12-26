# DocuMind AI — Operations, Backup & Disaster Recovery

## 1. Persistent Data Locations

| Component | Production Path / Service | Purpose |
|---|---|---|
| Relational DB | Managed PostgreSQL (`DATABASE_URL`) or `/app/storage/documind.db` | Users, workspaces, documents, chats, messages, ingestion jobs, schema migrations |
| Vector Store | `/app/storage/chroma` (`CHROMA_PERSIST_DIRECTORY`) | Chunk embeddings and workspace-filtered metadata |
| Uploaded Files | `/app/storage/uploads` (`UPLOAD_DIRECTORY`) | Original PDF, DOCX, TXT, MD, and image files |
| Lexical Index | `/app/storage/bm25` (`BM25_DIRECTORY`) | Persisted per-workspace BM25 chunk snapshots |

> **Important:** Backups must be stored off-host (e.g., S3, GCS, Render Postgres automated snapshots, or encrypted external storage)—never solely on the same container filesystem.

---

## 2. Backup Procedures

### PostgreSQL (Recommended for Production)
```bash
pg_dump "$DATABASE_URL" -Fc -f "documind_pg_$(date +%Y%m%d_%H%M%S).dump"
```

### SQLite (Single-Instance Disk Mode)
Use SQLite's online backup API (safe with WAL mode):
```bash
python -c "import sqlite3; src=sqlite3.connect('/app/storage/documind.db'); dst=sqlite3.connect('/tmp/documind_backup.db'); src.backup(dst); dst.close(); src.close()"
```

### Uploaded Files & ChromaDB Vectors
Archive `/app/storage/uploads` and `/app/storage/chroma` from the persistent disk to off-host object storage on a daily schedule.

---

## 3. Disaster Recovery & Index Reconstruction

1. **Restore Relational DB**: Restore the PostgreSQL dump (`pg_restore`) or SQLite backup file.
2. **Restore Uploaded Files**: Restore `/app/storage/uploads`.
3. **Rebuild Vector & BM25 Indexes (if ChromaDB/BM25 disk is lost)**:
   - BM25 snapshots (`/app/storage/bm25/*.json`) automatically reconstruct from ChromaDB on the next query if deleted.
   - If ChromaDB is lost while `uploads/` and the relational DB are intact, trigger `POST /api/documents/{document_id}/reprocess` for each document to re-chunk, re-embed, and repopulate ChromaDB + BM25.
4. **Verify Restoration**:
   - Check `GET /ready` (`database: true`, `chromadb: true`, `jwt_configured: true`).
   - Check `GET /health/worker` for queue health.
   - Verify an existing test user can log in and query an existing document.

---

## 4. Migration Rollback Considerations
- Schema migrations are tracked in `schema_migrations` (`app/database/migrations.py`) and are strictly additive (`ALTER TABLE ... ADD COLUMN` / `CREATE TABLE IF NOT EXISTS`).
- Always take a DB snapshot before deploying schema changes. Rolling back application code without dropping additive columns preserves existing user accounts and data safely.
