from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import auth, chat, chats, documents, health, summaries
from app.config import get_settings
from app.database.connection import init_db
from app.middleware.observability import RequestObservabilityMiddleware
from app.middleware.rate_limit import RateLimitMiddleware
from app.middleware.security import SecurityHeadersMiddleware
from app.services.job_queue import ingestion_queue


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    settings.validate_production_config()
    init_db()
    ingestion_queue.start()
    try:
        yield
    finally:
        ingestion_queue.shutdown()


def create_app() -> FastAPI:
    settings = get_settings()
    show_docs = settings.ENABLE_DOCS or settings.DEBUG
    app = FastAPI(
        title=settings.APP_NAME,
        version=settings.APP_VERSION,
        description="DocuMind AI — Intelligent RAG Document Question-Answering API",
        docs_url="/docs" if show_docs else None,
        redoc_url="/redoc" if show_docs else None,
        openapi_url="/openapi.json" if show_docs else None,
        lifespan=lifespan,
    )

    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(RequestObservabilityMiddleware)
    app.add_middleware(RateLimitMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(documents.router)
    app.include_router(chats.router)
    app.include_router(chat.router)
    app.include_router(summaries.router)

    return app


app = create_app()
