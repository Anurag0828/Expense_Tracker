"""
Task Status API — Check processing status and results.
"""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.engine import get_db
from src.db import repositories
from src.schemas.task import TaskResponse
from src.schemas.expense import ExpenseResponse

router = APIRouter(prefix="/api", tags=["tasks"])


@router.get("/tasks/{task_id}", response_model=TaskResponse)
async def get_task_status(
    task_id: str,
    db: AsyncSession = Depends(get_db),
):
    """Get the current status and progress of a processing task."""
    task = await repositories.get_task(db, task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")

    return TaskResponse.model_validate(task)


@router.get("/tasks/{task_id}/expenses", response_model=list[ExpenseResponse])
async def get_task_expenses(
    task_id: str,
    db: AsyncSession = Depends(get_db),
):
    """Get all expenses extracted by a specific task."""
    task = await repositories.get_task(db, task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")

    expenses = await repositories.get_expenses_by_task(db, task_id)
    return [ExpenseResponse.model_validate(e) for e in expenses]
