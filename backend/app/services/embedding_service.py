import time
from typing import List
from google import genai

from app.config import get_settings
from app.utils.logging import get_logger

logger = get_logger(__name__)


class EmbeddingService:
    """Generates vector embeddings using the official Google Gen AI SDK."""

    def __init__(self):
        self.settings = get_settings()
        self._client = None

    @property
    def client(self) -> genai.Client:
        if not self.settings.GEMINI_API_KEY:
            raise ValueError(
                "GEMINI_API_KEY is not configured. Set it in backend/.env to enable embeddings."
            )
        if self._client is None:
            self._client = genai.Client(api_key=self.settings.GEMINI_API_KEY)
        return self._client

    def embed_texts(self, texts: List[str], batch_size: int = 32) -> List[List[float]]:
        """Embed a list of document chunks with retry logic."""
        if not texts:
            return []

        all_embeddings: List[List[float]] = []
        for i in range(0, len(texts), batch_size):
            batch = texts[i : i + batch_size]
            embeddings = self._embed_batch_with_retry(batch)
            all_embeddings.extend(embeddings)
        return all_embeddings

    def embed_query(self, query: str) -> List[float]:
        """Embed a single user query."""
        result = self._embed_batch_with_retry([query])
        return result[0]

    def _embed_batch_with_retry(self, batch: List[str], max_retries: int = 3) -> List[List[float]]:
        # Validate client/API key immediately without retrying on missing config
        client = self.client

        delay = 1.0
        last_error: Exception | None = None

        for attempt in range(1, max_retries + 1):
            try:
                response = client.models.embed_content(
                    model=self.settings.GEMINI_EMBEDDING_MODEL,
                    contents=batch,
                )
                return [list(e.values) for e in response.embeddings]
            except ValueError:
                raise
            except Exception as exc:
                last_error = exc
                logger.warning(
                    "Embedding API attempt %d/%d failed: %s", attempt, max_retries, exc
                )
                if attempt < max_retries:
                    time.sleep(delay)
                    delay *= 2

        raise RuntimeError(f"Embedding generation failed after {max_retries} attempts: {last_error}")
