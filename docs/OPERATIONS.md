# DocuMind AI — Operations, Backup & Disaster Recovery

## 1. Persistent Data Locations & Services

| Component | Production Path / Service | Purpose |
|---|---|---|
| Relational DB | Managed PostgreSQL (`DATABASE_URL`) or `/app/storage/documind.db` | Users, workspaces, documents, chats, messages, ingestion jobs, worker heartbeats, schema migrations |
| Shared Rate-Limit Store | Managed Redis (`REDIS_URL`) | Atomic distributed rate limiting across multiple API instances |
| Vector Store | `/app/storage/chroma` (`CHROMA_PERSIST_DIRECTORY`) | Chunk embeddings and workspace-filtered metadata |
| Uploaded Files | `/app/storage/uploads` (`UPLOAD_DIRECTORY`) | Original PDF, DOCX, TXT, MD, and image files |
| Lexical Index | `/app/storage/bm25` (`BM25_DIRECTORY`) | Cross-process locked per-workspace BM25 chunk snapshots |

> **Important:** Backups must be stored off-host (e.g., S3, GCS, Render Postgres automated snapshots, or encrypted external storage)—never solely on the same container filesystem.

---

## 2. Redis & Distributed Rate Limiting

- Set `REDIS_URL=redis://...` (or `rediss://...` for TLS) to enable atomic Lua-script (`INCR` + `EXPIRE`) rate limiting across multiple API instances.
- Configure `TRUSTED_PROXIES` (comma-separated IPs/CIDRs or `*` behind a known reverse proxy) so `X-Forwarded-For` is only honored from trusted proxies.
- `AUTH_RATE_LIMIT_PER_MINUTE` (default `20`) protects `/api/auth/login` and `/api/auth/register` separately from `RATE_LIMIT_REQUESTS_PER_MINUTE` (default `60`).
- Set `RATE_LIMIT_FAIL_CLOSED_AUTH=true` if auth endpoints must return `503` when Redis is unreachable; otherwise, or when `REDIS_URL` is unset (local dev), the app falls back to a bounded single-instance in-memory sliding window (not distributed across replicas).

---

## 3. Worker Heartbeat, Health & Cross-Process Concurrency

- **Worker Liveness (`GET /health/worker`)**: Workers register and renew heartbeats in `worker_heartbeats` every `WORKER_HEARTBEAT_INTERVAL_SECONDS` (default `15s`). Any worker not seen within `WORKER_STALE_THRESHOLD_SECONDS` (default `60s`) is classified as stale; `/health/worker` returns `503` if zero active workers are alive or the DB is unreachable.
- **External Worker Mode**: Set `WORKER_MODE=external` on the Render Web Service and run `python worker.py` on a Render Background Worker sharing the same `DATABASE_URL` and `/app/storage` disk. *(Note: Render services do **not** share local disks across separate services unless using a shared network/external store; for single-instance Render deployments with `/app/storage`, keep `WORKER_MODE=embedded`.)*
- **Lease Ownership & Recovery**: Jobs are claimed with an atomic conditional `UPDATE` (`claim_job`) and renewed by a background lease heartbeat (`INGESTION_HEARTBEAT_SECONDS`). A worker that loses its lease cannot overwrite completion status (`complete_job_if_owned`).
- **BM25 Cross-Process Safety & Deployment Topology**: `WorkspaceBM25Cache` serializes snapshot read-modify-write operations with OS file locks (`fcntl.flock` / `msvcrt.locking`) and atomic `os.replace()`. **Important:** Cross-process file locking assumes API and worker processes access the **same filesystem** (such as `WORKER_MODE=embedded` on a single Render service with `/app/storage`). Separate Render services do **not** share local disks; if you scale to separate API and worker services or multiple replicas, move file storage to object storage (S3/GCS) and use a shared vector/lexical search service (or Redis-backed index) rather than local disk snapshots.

---

## 4. Backup & Verified Restoration Procedure

### PostgreSQL (Recommended for Production)
```bash
pg_dump "$DATABASE_URL" -Fc -f "documind_pg_$(date +%Y%m%d_%H%M%S).dump"
```

### SQLite (Single-Instance Disk Mode)
```bash
python -c "import sqlite3; src=sqlite3.connect('/app/storage/documind.db'); dst=sqlite3.connect('/tmp/documind_backup.db'); src.backup(dst); dst.close(); src.close()"
```

### Restoration & Verification Steps
1. Restore PostgreSQL (`pg_restore`) or SQLite backup file, and restore `/app/storage/uploads`.
2. Delete stale `/app/storage/bm25/*.json` if needed—BM25 snapshots reconstruct automatically from ChromaDB on first query.
3. If ChromaDB was lost, trigger `POST /api/documents/{document_id}/reprocess` for stored documents.
4. Verify `GET /ready` (`database: true`, `chromadb: true`, `jwt_configured: true`) and `GET /health/worker` (`status: "ok"`, `active_workers >= 1`).

---

## 5. Troubleshooting & Known Limitations
- **Render Free Tier**: Without a paid Persistent Disk at `/app/storage` and managed PostgreSQL + Redis, local SQLite/uploads/ChromaDB/BM25 files reset on container sleep/redeploy.
- **Multi-Service Render Split**: Separate Render Web + Background Worker services cannot share a Render Persistent Disk; use `WORKER_MODE=embedded` on a single Render instance with `/app/storage`, or move file storage to S3/GCS and vectors to a hosted vector DB before splitting into multiple instances.
