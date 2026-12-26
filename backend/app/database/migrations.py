from sqlalchemy import Engine, inspect, text

from app.utils.logging import get_logger

logger = get_logger(__name__)

MIGRATIONS = [
    (
        "001_workspace_owner_id",
        "Add owner_id column to workspaces if missing",
    ),
    (
        "002_ingestion_jobs_table",
        "Ensure ingestion_jobs table exists for durable background processing",
    ),
    (
        "003_ingestion_job_leases",
        "Add worker_id and lease_expires_at columns to ingestion_jobs",
    ),
    (
        "004_worker_heartbeats_table",
        "Ensure worker_heartbeats table exists for genuine worker liveness monitoring",
    ),
]


def run_migrations(engine: Engine) -> None:
    """Run idempotent, tracked schema migrations across SQLite and PostgreSQL."""
    with engine.begin() as conn:
        conn.execute(
            text(
                "CREATE TABLE IF NOT EXISTS schema_migrations ("
                "version VARCHAR(64) PRIMARY KEY, "
                "description VARCHAR(255) NOT NULL, "
                "applied_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP"
                ")"
            )
        )
        applied = {
            row[0]
            for row in conn.execute(text("SELECT version FROM schema_migrations")).fetchall()
        }

        inspector = inspect(conn)

        if "001_workspace_owner_id" not in applied:
            if inspector.has_table("workspaces"):
                cols = {c["name"] for c in inspector.get_columns("workspaces")}
                if "owner_id" not in cols:
                    conn.execute(text("ALTER TABLE workspaces ADD COLUMN owner_id VARCHAR(64)"))
            conn.execute(
                text(
                    "INSERT INTO schema_migrations (version, description) "
                    "VALUES (:v, :d)"
                ),
                {"v": "001_workspace_owner_id", "d": MIGRATIONS[0][1]},
            )
            logger.info("Applied migration 001_workspace_owner_id")

        if "002_ingestion_jobs_table" not in applied:
            conn.execute(
                text(
                    "INSERT INTO schema_migrations (version, description) "
                    "VALUES (:v, :d)"
                ),
                {"v": "002_ingestion_jobs_table", "d": MIGRATIONS[1][1]},
            )
            logger.info("Applied migration 002_ingestion_jobs_table")

        if "003_ingestion_job_leases" not in applied:
            if inspector.has_table("ingestion_jobs"):
                cols = {c["name"] for c in inspector.get_columns("ingestion_jobs")}
                if "worker_id" not in cols:
                    conn.execute(text("ALTER TABLE ingestion_jobs ADD COLUMN worker_id VARCHAR(64)"))
                if "lease_expires_at" not in cols:
                    conn.execute(text("ALTER TABLE ingestion_jobs ADD COLUMN lease_expires_at TIMESTAMP"))
            conn.execute(
                text(
                    "INSERT INTO schema_migrations (version, description) "
                    "VALUES (:v, :d)"
                ),
                {"v": "003_ingestion_job_leases", "d": MIGRATIONS[2][1]},
            )
            logger.info("Applied migration 003_ingestion_job_leases")

        if "004_worker_heartbeats_table" not in applied:
            conn.execute(
                text(
                    "INSERT INTO schema_migrations (version, description) "
                    "VALUES (:v, :d)"
                ),
                {"v": "004_worker_heartbeats_table", "d": MIGRATIONS[3][1]},
            )
            logger.info("Applied migration 004_worker_heartbeats_table")
