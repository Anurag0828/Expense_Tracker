"""
Upload API — Handles ZIP file uploads and triggers processing.
"""

import asyncio
import os

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, UploadFile, File
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.logging_config import get_logger
from src.db.engine import get_db
from src.db.models import ProcessingTask
from src.db import repositories
from src.schemas.task import TaskResponse
from src.services.expense_extractor import process_zip_pipeline
from src.utils.file_storage import save_upload
from src.utils.progress import ProgressTracker

logger = get_logger(__name__)

router = APIRouter(prefix="/api", tags=["upload"])


@router.post("/upload", response_model=TaskResponse)
async def upload_zip(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
):
    """
    Upload a WhatsApp export ZIP file for processing.

    The file is saved, a processing task is created, and the
    AI pipeline is started in the background.
    """
    # Validate file
    if not file.filename:
        raise HTTPException(status_code=400, detail="No file provided")

    if not file.filename.lower().endswith(".zip"):
        raise HTTPException(status_code=400, detail="Only ZIP files are accepted")

    # Read file content
    content = await file.read()

    # Check file size
    max_size = settings.MAX_FILE_SIZE_MB * 1024 * 1024
    if len(content) > max_size:
        raise HTTPException(
            status_code=413,
            detail=f"File too large. Max size: {settings.MAX_FILE_SIZE_MB}MB",
        )

    # Save file
    task_id, file_path = await save_upload(content, file.filename)

    # Create processing task
    task = ProcessingTask(
        id=task_id,
        status="queued",
        file_name=file.filename,
        file_path=file_path,
    )
    await repositories.create_task(db, task)
    await db.commit()

    logger.info(f"Upload received: {file.filename} → task {task_id}")

    # Start processing in background
    background_tasks.add_task(_run_pipeline, task_id, file_path, file.filename)

    return TaskResponse(
        id=task_id,
        status="queued",
        file_name=file.filename,
        progress=0.0,
        current_stage="queued",
    )


async def _run_pipeline(task_id: str, file_path: str, file_name: str) -> None:
    """Run the full AI pipeline in the background."""
    from src.db.engine import async_session_factory

    progress = ProgressTracker(task_id=task_id)

    async with async_session_factory() as db:
        try:
            task = await repositories.get_task(db, task_id)
            if not task:
                logger.error(f"Task {task_id} not found")
                return

            await process_zip_pipeline(db, task, progress)
            await db.commit()

        except Exception as e:
            logger.error(f"Pipeline background task failed: {e}", exc_info=True)
            await repositories.update_task_status(
                db, task_id, "failed",
                error_message=str(e),
            )
            await db.commit()
