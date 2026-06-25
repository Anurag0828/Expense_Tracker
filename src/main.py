"""
Multi-Modal AI Expense Pipeline — FastAPI Application Entry Point.

Serves the web UI, REST API, and WebSocket endpoints.
Run with: uvicorn src.main:app --reload
"""

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from src.api.router import api_router
from src.core.config import settings
from src.core.logging_config import setup_logging, get_logger
from src.db.engine import init_db, close_db

logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application startup and shutdown lifecycle."""
    # Startup
    setup_logging("DEBUG" if settings.DEBUG else "INFO")
    logger.info("[STARTUP] Starting Multi-Modal AI Expense Pipeline...")
    logger.info(f"   OCR: NVIDIA Nemotron OCR v2")
    logger.info(f"   VLM: {settings.NVIDIA_VLM_MODEL}")

    # Initialize database
    await init_db()
    logger.info("   Database initialized")

    # Ensure directories exist
    settings.upload_path
    settings.output_path
    logger.info(f"   Uploads: {settings.UPLOAD_DIR}")
    logger.info(f"   Outputs: {settings.OUTPUT_DIR}")
    logger.info("[READY] Open http://localhost:8000 in your browser")

    yield

    # Shutdown
    await close_db()
    logger.info("[SHUTDOWN] Shutting down...")


app = FastAPI(
    title="Multi-Modal AI Expense Pipeline",
    description="Process WhatsApp images and chat data with OCR + VLM for expense extraction",
    version="1.0.0",
    lifespan=lifespan,
)

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# API routes
app.include_router(api_router)

# Serve static frontend files
static_dir = Path(__file__).parent.parent / "static"
if static_dir.exists():
    app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

    # Serve index.html at root
    from fastapi.responses import FileResponse

    @app.get("/")
    async def serve_index():
        return FileResponse(str(static_dir / "index.html"))


# Health check
@app.get("/health")
async def health_check():
    return {
        "status": "healthy",
        "service": "expense-pipeline",
        "ocr_model": "nvidia/nemotron-ocr-v2",
        "vlm_model": settings.NVIDIA_VLM_MODEL,
    }
