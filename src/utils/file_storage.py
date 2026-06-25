"""
File storage utilities — saving and retrieving uploaded files.
"""

import os
import shutil
import uuid
from pathlib import Path

from src.core.config import settings
from src.core.logging_config import get_logger

logger = get_logger(__name__)


async def save_upload(file_content: bytes, original_filename: str) -> tuple[str, str]:
    """
    Save an uploaded file to the upload directory.

    Returns:
        Tuple of (task_id, file_path)
    """
    task_id = str(uuid.uuid4())
    task_dir = settings.upload_path / task_id
    task_dir.mkdir(parents=True, exist_ok=True)

    file_path = task_dir / original_filename
    file_path.write_bytes(file_content)

    logger.info(f"Saved upload: {original_filename} → {file_path} ({len(file_content)} bytes)")
    return task_id, str(file_path)


def cleanup_task_files(task_id: str) -> None:
    """Remove all files associated with a task."""
    task_dir = settings.upload_path / task_id
    if task_dir.exists():
        shutil.rmtree(task_dir)
        logger.info(f"Cleaned up files for task {task_id}")
