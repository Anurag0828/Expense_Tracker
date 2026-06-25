"""
Database repository layer — CRUD operations for all models.
"""

from typing import Optional

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.models import Expense, OCRCorrection, ProcessedItem, ProcessingTask


# ─── Processing Tasks ───────────────────────────────────────────

async def create_task(db: AsyncSession, task: ProcessingTask) -> ProcessingTask:
    db.add(task)
    await db.flush()
    return task


async def get_task(db: AsyncSession, task_id: str) -> Optional[ProcessingTask]:
    result = await db.execute(select(ProcessingTask).where(ProcessingTask.id == task_id))
    return result.scalar_one_or_none()


async def update_task_status(
    db: AsyncSession,
    task_id: str,
    status: str,
    progress: float = None,
    stage: str = None,
    **kwargs,
) -> None:
    values = {"status": status}
    if progress is not None:
        values["progress"] = progress
    if stage is not None:
        values["current_stage"] = stage
    values.update(kwargs)
    await db.execute(
        update(ProcessingTask).where(ProcessingTask.id == task_id).values(**values)
    )
    await db.flush()


# ─── Expenses ────────────────────────────────────────────────────

async def create_expense(db: AsyncSession, expense: Expense) -> Expense:
    db.add(expense)
    await db.flush()
    return expense


async def create_expenses_bulk(db: AsyncSession, expenses: list[Expense]) -> list[Expense]:
    db.add_all(expenses)
    await db.flush()
    return expenses


async def get_expenses_by_task(db: AsyncSession, task_id: str) -> list[Expense]:
    result = await db.execute(
        select(Expense)
        .where(Expense.task_id == task_id, Expense.is_duplicate == False)
        .order_by(Expense.date, Expense.created_at)
    )
    return list(result.scalars().all())


# ─── Processed Items (Incremental Index) ────────────────────────

async def is_item_processed(db: AsyncSession, content_hash: str) -> bool:
    result = await db.execute(
        select(ProcessedItem.id).where(ProcessedItem.content_hash == content_hash)
    )
    return result.scalar_one_or_none() is not None


async def mark_item_processed(
    db: AsyncSession,
    content_hash: str,
    item_type: str,
    source_file: str = None,
    original_filename: str = None,
    task_id: str = None,
) -> None:
    item = ProcessedItem(
        content_hash=content_hash,
        item_type=item_type,
        source_file=source_file,
        original_filename=original_filename,
        task_id=task_id,
    )
    db.add(item)
    await db.flush()


# ─── OCR Corrections (VLM Feedback) ─────────────────────────────

async def get_ocr_corrections(db: AsyncSession) -> list[OCRCorrection]:
    result = await db.execute(
        select(OCRCorrection).order_by(OCRCorrection.occurrences.desc())
    )
    return list(result.scalars().all())


async def add_ocr_correction(
    db: AsyncSession,
    ocr_text: str,
    corrected_text: str,
    field_name: str,
    context: str = None,
) -> None:
    # Check if this correction pattern already exists
    result = await db.execute(
        select(OCRCorrection).where(
            OCRCorrection.ocr_text == ocr_text,
            OCRCorrection.corrected_text == corrected_text,
            OCRCorrection.field_name == field_name,
        )
    )
    existing = result.scalar_one_or_none()

    if existing:
        existing.occurrences += 1
    else:
        correction = OCRCorrection(
            ocr_text=ocr_text,
            corrected_text=corrected_text,
            field_name=field_name,
            context=context,
        )
        db.add(correction)
    await db.flush()
