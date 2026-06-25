"""
Google Drive API endpoints — listing files and starting processing from Google Drive folder.
"""

import os
import uuid
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.logging_config import get_logger
from src.db.engine import get_db, async_session_factory
from src.db.models import ProcessingTask
from src.db import repositories
from src.schemas.task import TaskResponse
from src.services import gdrive_service
from src.services.expense_extractor import process_zip_pipeline
from src.utils.progress import ProgressTracker

logger = get_logger(__name__)

router = APIRouter(prefix="/api/gdrive", tags=["gdrive"])


@router.get("/files")
async def list_gdrive_files():
    """List zip files inside the configured public Google Drive folder."""
    if not settings.GDRIVE_FOLDER_URL:
        raise HTTPException(
            status_code=400,
            detail="GDRIVE_FOLDER_URL is not configured in environment variables",
        )
    
    files = await gdrive_service.list_files_in_public_folder(settings.GDRIVE_FOLDER_URL)
    return files


@router.post("/process/{file_id}", response_model=TaskResponse)
async def process_gdrive_file(
    file_id: str,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
):
    """
    Trigger download and processing of a ZIP file by ID from Google Drive.
    Downloads the file in a background task, saving it in uploads/{file_id}.zip,
    then runs the standard AI expense pipeline.
    """
    if not settings.GDRIVE_FOLDER_URL:
        raise HTTPException(
            status_code=400,
            detail="GDRIVE_FOLDER_URL is not configured in environment variables",
        )

    # 1. Fetch file list to verify the file exists and get its friendly name
    files = await gdrive_service.list_files_in_public_folder(settings.GDRIVE_FOLDER_URL)
    file_item = next((f for f in files if f["id"] == file_id), None)
    
    if file_item:
        friendly_name = file_item["name"]
    else:
        # Fallback if list fails or file isn't found in current list
        friendly_name = f"gdrive_{file_id}.zip"
        if not friendly_name.endswith(".zip"):
            friendly_name += ".zip"

    # Create task ID and local storage path
    task_id = str(uuid.uuid4())
    # Ensure it's named safe on disk
    file_path = os.path.join(settings.UPLOAD_DIR, f"{file_id}.zip")

    # 2. Create queued processing task in DB
    task = ProcessingTask(
        id=task_id,
        status="queued",
        file_name=friendly_name,
        file_path=file_path,
    )
    await repositories.create_task(db, task)
    await db.commit()

    logger.info(f"GDrive processing requested: file_id={file_id} ({friendly_name}) → task_id={task_id}")

    # 3. Add to background tasks
    background_tasks.add_task(
        _run_gdrive_pipeline, 
        task_id=task_id, 
        file_id=file_id, 
        file_path=file_path, 
        friendly_name=friendly_name
    )

    return TaskResponse(
        id=task_id,
        status="queued",
        file_name=friendly_name,
        progress=0.0,
        current_stage="queued",
    )


async def _run_gdrive_pipeline(
    task_id: str, 
    file_id: str, 
    file_path: str, 
    friendly_name: str
) -> None:
    """Download Google Drive file and trigger AI processing pipeline."""
    progress = ProgressTracker(task_id=task_id)

    # Step 1: Update progress status to downloading
    await progress.update("downloading_gdrive", 2, "Downloading file from Google Drive...")

    # Step 2: Perform the download
    # Run synchronous download in a threadpool to prevent blocking the async loop
    import anyio
    download_success = await anyio.to_thread.run_sync(
        gdrive_service.download_file_from_gdrive,
        file_id,
        file_path
    )

    async with async_session_factory() as db:
        if not download_success:
            logger.error(f"Failed to download Google Drive file ID {file_id} for task {task_id}")
            await repositories.update_task_status(
                db, task_id, "failed",
                error_message="Failed to download ZIP file from Google Drive",
                current_stage="failed",
            )
            await db.commit()
            await progress.update("failed", -1, "Error: Failed to download ZIP file from Google Drive")
            return

        try:
            task = await repositories.get_task(db, task_id)
            if not task:
                logger.error(f"Task {task_id} not found after download")
                return

            # Update stage and proceed with standard pipeline
            await progress.update("extracting_zip", 5, "Download complete. Extracting ZIP file...")
            await process_zip_pipeline(db, task, progress)
            await db.commit()

        except Exception as e:
            logger.error(f"GDrive pipeline background task failed: {e}", exc_info=True)
            await repositories.update_task_status(
                db, task_id, "failed",
                error_message=str(e),
                current_stage="failed",
            )
            await db.commit()
            await progress.update("failed", -1, f"Error: {str(e)}")
