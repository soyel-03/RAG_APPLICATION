from functools import lru_cache
import os
from pathlib import Path
from typing import List
from pydantic_settings import BaseSettings, SettingsConfigDict


BACKEND_DIR = Path(__file__).resolve().parent.parent
# Inside Docker (/app), storage lives at /app/storage; locally it lives at <repo>/storage
DEFAULT_STORAGE_DIR = (
    BACKEND_DIR / "storage"
    if (BACKEND_DIR / "storage").exists() or BACKEND_DIR == Path("/app")
    else BACKEND_DIR.parent / "storage"
)
_DEV_FALLBACK_JWT_SECRET = "documind-local-dev-secret-change-in-production"


def _resolve_storage_path(raw_path: str, default_subpath: str) -> str:
    """Resolve storage paths consistently regardless of current working directory."""
    if not raw_path:
        return str((DEFAULT_STORAGE_DIR / default_subpath).resolve())
    p = Path(raw_path)
    if p.is_absolute():
        return str(p)
    # Safeguard: inside Docker (/app), '../storage/...' would escape to '/storage/...'
    # instead of the '/app/storage' persistent disk mount.
    if BACKEND_DIR == Path("/app") and raw_path.startswith("../storage"):
        rel = raw_path.replace("../storage/", "", 1).replace("../storage", "")
        return str((Path("/app/storage") / rel).resolve())
    return str((BACKEND_DIR / p).resolve())


def _resolve_database_url(raw_url: str) -> str:
    if not raw_url:
        db_file = (DEFAULT_STORAGE_DIR / "documind.db").resolve()
        return f"sqlite:///{db_file.as_posix()}"
    if raw_url.startswith("postgres://"):
        return raw_url.replace("postgres://", "postgresql://", 1)
    if raw_url.startswith("sqlite:///"):
        raw_path = raw_url.replace("sqlite:///", "", 1)
        if raw_path == ":memory:":
            return raw_url
        resolved = Path(_resolve_storage_path(raw_path, "documind.db"))
        return f"sqlite:///{resolved.as_posix()}"
    return raw_url


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=str(BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "DocuMind AI"
    APP_VERSION: str = "1.2.0"
    ENVIRONMENT: str = "development"
    DEBUG: bool = False
    ENABLE_DOCS: bool = False

    # Gemini API
    GEMINI_API_KEY: str = ""
    GEMINI_CHAT_MODEL: str = "gemini-3.5-flash-lite"
    GEMINI_EMBEDDING_MODEL: str = "gemini-embedding-001"
    GEMINI_TIMEOUT_SECONDS: int = 45

    # Authentication (JWT)
    JWT_SECRET_KEY: str = ""
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 10080  # 7 days

    # Storage & Databases
    CHROMA_PERSIST_DIRECTORY: str = ""
    CHROMA_COLLECTION_NAME: str = "documind_chunks"
    DATABASE_URL: str = ""
    UPLOAD_DIRECTORY: str = ""
    BM25_DIRECTORY: str = ""
    MAX_UPLOAD_SIZE_MB: int = 25

    # Background Worker Queue
    WORKER_MODE: str = "embedded"  # "embedded" | "external"
    INGESTION_WORKERS: int = 2
    INGESTION_MAX_RETRIES: int = 3
    INGESTION_JOB_TIMEOUT_SECONDS: int = 300
    INGESTION_LEASE_SECONDS: int = 120
    INGESTION_HEARTBEAT_SECONDS: int = 30
    GEMINI_MAX_CONCURRENT_REQUESTS: int = 5

    # Chunking & Retrieval
    CHUNK_SIZE: int = 1000
    CHUNK_OVERLAP: int = 200
    RETRIEVAL_TOP_K: int = 6
    RETRIEVAL_SCORE_THRESHOLD: float = 0.20
    RETRIEVAL_HYBRID_ALPHA: float = 0.70
    RETRIEVAL_ENABLE_RERANKING: bool = True

    # Worker Heartbeat Health
    WORKER_HEARTBEAT_INTERVAL_SECONDS: int = 15
    WORKER_STALE_THRESHOLD_SECONDS: int = 60

    # Security, Redis & CORS
    CORS_ORIGINS: str = "http://localhost:3000,http://127.0.0.1:3000"
    REDIS_URL: str = ""
    RATE_LIMIT_REQUESTS_PER_MINUTE: int = 60
    AUTH_RATE_LIMIT_PER_MINUTE: int = 20
    RATE_LIMIT_FAIL_CLOSED_AUTH: bool = False
    TRUSTED_PROXIES: str = ""

    # OCR
    TESSERACT_CMD: str = ""

    @property
    def is_production(self) -> bool:
        return (
            self.ENVIRONMENT.lower() == "production"
            or os.getenv("RENDER", "").lower() == "true"
        )

    @property
    def resolved_chroma_dir(self) -> str:
        return _resolve_storage_path(self.CHROMA_PERSIST_DIRECTORY, "chroma")

    @property
    def resolved_upload_dir(self) -> str:
        return _resolve_storage_path(self.UPLOAD_DIRECTORY, "uploads")

    @property
    def resolved_bm25_dir(self) -> str:
        return _resolve_storage_path(self.BM25_DIRECTORY, "bm25")

    @property
    def resolved_database_url(self) -> str:
        return _resolve_database_url(self.DATABASE_URL)

    @property
    def jwt_secret(self) -> str:
        if self.JWT_SECRET_KEY and len(self.JWT_SECRET_KEY.strip()) >= 16:
            return self.JWT_SECRET_KEY.strip()
        if self.is_production:
            raise RuntimeError(
                "JWT_SECRET_KEY must be set (min 16 chars) in production so user sessions persist across restarts."
            )
        return _DEV_FALLBACK_JWT_SECRET

    @property
    def cors_origins_list(self) -> List[str]:
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]

    @property
    def trusted_proxies_set(self) -> set[str]:
        return {p.strip() for p in self.TRUSTED_PROXIES.split(",") if p.strip()}

    @property
    def max_upload_size_bytes(self) -> int:
        return self.MAX_UPLOAD_SIZE_MB * 1024 * 1024

    def validate_production_config(self) -> None:
        _ = self.jwt_secret

    def ensure_directories(self) -> None:
        Path(self.resolved_chroma_dir).mkdir(parents=True, exist_ok=True)
        Path(self.resolved_upload_dir).mkdir(parents=True, exist_ok=True)
        Path(self.resolved_bm25_dir).mkdir(parents=True, exist_ok=True)
        db_url = self.resolved_database_url
        if db_url.startswith("sqlite:///"):
            db_path = db_url.replace("sqlite:///", "", 1)
            if db_path != ":memory:":
                Path(db_path).parent.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.ensure_directories()
    return settings
