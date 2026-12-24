from functools import lru_cache
from pathlib import Path
import secrets
from typing import List
from pydantic_settings import BaseSettings, SettingsConfigDict


_EPHEMERAL_JWT_SECRET = secrets.token_urlsafe(48)


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "DocuMind AI"
    APP_VERSION: str = "1.1.0"
    DEBUG: bool = False
    ENABLE_DOCS: bool = False

    # Gemini API
    GEMINI_API_KEY: str = ""
    GEMINI_CHAT_MODEL: str = "gemini-3.5-flash-lite"
    GEMINI_EMBEDDING_MODEL: str = "gemini-embedding-001"

    # Authentication (JWT)
    JWT_SECRET_KEY: str = ""
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 10080  # 7 days

    # ChromaDB
    CHROMA_PERSIST_DIRECTORY: str = "../storage/chroma"
    CHROMA_COLLECTION_NAME: str = "documind_chunks"

    # Database
    DATABASE_URL: str = "sqlite:///../storage/documind.db"

    # File Uploads
    UPLOAD_DIRECTORY: str = "../storage/uploads"
    MAX_UPLOAD_SIZE_MB: int = 25

    # Chunking & Retrieval
    CHUNK_SIZE: int = 1000
    CHUNK_OVERLAP: int = 200
    RETRIEVAL_TOP_K: int = 6
    RETRIEVAL_SCORE_THRESHOLD: float = 0.20
    RETRIEVAL_HYBRID_ALPHA: float = 0.70
    RETRIEVAL_ENABLE_RERANKING: bool = True

    # Security & CORS
    CORS_ORIGINS: str = "http://localhost:3000,http://127.0.0.1:3000"
    RATE_LIMIT_REQUESTS_PER_MINUTE: int = 60

    # OCR
    TESSERACT_CMD: str = ""

    @property
    def jwt_secret(self) -> str:
        return self.JWT_SECRET_KEY or _EPHEMERAL_JWT_SECRET

    @property
    def cors_origins_list(self) -> List[str]:
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]

    @property
    def max_upload_size_bytes(self) -> int:
        return self.MAX_UPLOAD_SIZE_MB * 1024 * 1024

    def ensure_directories(self) -> None:
        Path(self.CHROMA_PERSIST_DIRECTORY).mkdir(parents=True, exist_ok=True)
        Path(self.UPLOAD_DIRECTORY).mkdir(parents=True, exist_ok=True)
        if self.DATABASE_URL.startswith("sqlite:///"):
            db_path = self.DATABASE_URL.replace("sqlite:///", "", 1)
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.ensure_directories()
    return settings
