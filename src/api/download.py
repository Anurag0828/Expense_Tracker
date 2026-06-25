"""
Download API — Serve generated Excel files.
"""

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.engine import get_db
from src.db import repositories

router = APIRouter(prefix="/api", tags=["download"])


@router.get("/download/{task_id}")
async def download_excel(
    task_id: str,
    db: AsyncSession = Depends(get_db),
):
    """Download the generated Excel file for a completed task."""
    task = await repositories.get_task(db, task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")

    if task.status != "completed":
        raise HTTPException(
            status_code=400,
            detail=f"Task is not completed (status: {task.status})",
        )

    if not task.excel_path or not Path(task.excel_path).exists():
        raise HTTPException(status_code=404, detail="Excel file not found")

    return FileResponse(
        path=task.excel_path,
        filename=f"expenses_{task_id[:8]}.xlsx",
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
