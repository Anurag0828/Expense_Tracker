"""
Expense Extractor — Pipeline Orchestrator.

Orchestrates the full processing pipeline:
  1. Extract ZIP → images + chat.txt
  2. Check incremental index (skip already-processed items)
  3. Run OCR on new images
  4. Run VLM verification on OCR results
  5. Store VLM→OCR corrections
  6. Parse chat messages for cash transactions
  7. Deduplicate all expenses
  8. Generate Excel output
  9. Save to database
"""

import hashlib
import os
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.logging_config import get_logger
from src.db import repositories
from src.db.models import Expense, ProcessingTask
from src.schemas.expense import ChatExpense, VerifiedExpense
from src.services import (
    chat_parser,
    deduplication,
    excel_generator,
    ocr_service,
    vlm_ocr_feedback,
    vlm_service,
    zip_extractor,
)
from src.utils.progress import ProgressTracker

logger = get_logger(__name__)


async def process_zip_pipeline(
    db: AsyncSession,
    task: ProcessingTask,
    progress: ProgressTracker,
) -> None:
    """
    Full pipeline: ZIP → OCR → VLM → Dedup → Excel.

    Args:
        db: Async database session
        task: The processing task record
        progress: Progress tracker for real-time updates
    """
    try:
        # ── Stage 1: Extract ZIP ──
        await progress.update("extracting_zip", 2, "Extracting ZIP file...")
        zip_contents = zip_extractor.extract_whatsapp_zip(
            task.file_path,
            os.path.join(settings.UPLOAD_DIR, task.id),
        )

        task.total_images = len(zip_contents.image_files)
        task.total_chat_messages = 0  # Will be updated after parsing
        await repositories.update_task_status(
            db, task.id, "processing",
            total_images=task.total_images,
        )
        await progress.update("extracting_zip", 5, f"Found {len(zip_contents.image_files)} images")

        # ── Stage 2: Filter new items (incremental processing) ──
        await progress.update("checking_index", 6, "Checking for new items...")
        new_images = []
        for img_path in zip_contents.image_files:
            content_hash = _compute_file_hash(img_path)
            if not await repositories.is_item_processed(db, content_hash):
                new_images.append((img_path, content_hash))

        logger.info(f"Incremental: {len(new_images)}/{len(zip_contents.image_files)} new images to process")
        await progress.update(
            "checking_index", 8,
            f"{len(new_images)} new images to process (skipped {len(zip_contents.image_files) - len(new_images)} already processed)"
        )

        # ── Stage 3: Load OCR correction patterns ──
        corrections = await vlm_ocr_feedback.get_correction_patterns(db)
        logger.info(f"Loaded {len(corrections)} OCR correction patterns")

        # ── Stage 4: OCR + VLM on new images ──
        all_expenses: list[VerifiedExpense] = []
        total_new = len(new_images)

        for idx, (img_path, content_hash) in enumerate(new_images):
            img_name = Path(img_path).name
            pct = 8 + (idx / max(total_new, 1)) * 55  # 8% to 63%

            # OCR
            await progress.update(
                "ocr_processing", pct,
                f"OCR: Processing {img_name} ({idx + 1}/{total_new})",
                current=idx + 1, total=total_new,
            )
            ocr_result = await ocr_service.extract_text_from_image(img_path, corrections)

            # VLM Verification
            await progress.update(
                "vlm_verifying", pct + 2,
                f"VLM: Verifying {img_name} ({idx + 1}/{total_new})",
                current=idx + 1, total=total_new,
            )
            vlm_result = await vlm_service.verify_ocr_result(img_path, ocr_result)

            # Store corrections if VLM found mistakes
            if not vlm_result.is_ocr_correct:
                await vlm_ocr_feedback.process_corrections(db, ocr_result, vlm_result)

            # Build verified expense (VLM data takes priority over OCR)
            expense = _merge_ocr_vlm(ocr_result, vlm_result, img_path, content_hash)
            all_expenses.append(expense)

            # Mark as processed for incremental tracking
            await repositories.mark_item_processed(
                db, content_hash, "image",
                source_file=img_name,
                original_filename=img_name,
                task_id=task.id,
            )

            task.processed_images = idx + 1
            await repositories.update_task_status(
                db, task.id, "processing",
                processed_images=idx + 1,
            )

        # ── Stage 5: Parse chat messages ──
        await progress.update("chat_parsing", 65, "Parsing chat messages...")
        if zip_contents.chat_file:
            chat_result = chat_parser.parse_whatsapp_chat(zip_contents.chat_file)
            task.total_chat_messages = chat_result.total_messages

            # Filter already-processed chat messages
            new_chat_expenses = []
            for chat_exp in chat_result.expenses:
                msg_hash = _compute_text_hash(
                    f"{chat_exp.sender}:{chat_exp.timestamp}:{chat_exp.message}"
                )
                if not await repositories.is_item_processed(db, msg_hash):
                    new_chat_expenses.append(chat_exp)
                    await repositories.mark_item_processed(
                        db, msg_hash, "chat_message",
                        source_file=Path(zip_contents.chat_file).name,
                        task_id=task.id,
                    )

            # Convert chat expenses to VerifiedExpense format
            for chat_exp in new_chat_expenses:
                expense = _chat_to_verified(chat_exp)
                all_expenses.append(expense)

            task.processed_messages = len(new_chat_expenses)
            logger.info(f"Chat: {len(new_chat_expenses)} new expense messages")

        await progress.update("chat_parsing", 72, f"Found {len(all_expenses)} total transactions")

        # ── Stage 6: Deduplication ──
        await progress.update("deduplicating", 75, "Removing duplicates...")
        unique_expenses = deduplication.deduplicate_expenses(all_expenses)
        duplicates_removed = len(all_expenses) - len(unique_expenses)
        task.duplicates_removed = duplicates_removed

        await progress.update(
            "deduplicating", 80,
            f"Removed {duplicates_removed} duplicates → {len(unique_expenses)} unique transactions"
        )

        # ── Stage 7: Save to database ──
        await progress.update("saving", 82, "Saving to database...")
        db_expenses = []
        for exp in unique_expenses:
            db_expense = Expense(
                task_id=task.id,
                date=exp.date,
                vendor_name=exp.vendor_name,
                description=exp.description,
                amount=exp.amount,
                currency=exp.currency,
                category=exp.category,
                payment_mode=exp.payment_mode,
                source_type=exp.source_type,
                source_file=exp.source_file,
                sender=exp.sender,
                confidence=exp.confidence,
                ocr_verified=exp.ocr_verified,
                vlm_verified=exp.vlm_verified,
                raw_ocr=exp.raw_ocr,
                raw_vlm=exp.raw_vlm,
                raw_chat=exp.raw_chat,
                corrections=exp.corrections,
            )
            db_expenses.append(db_expense)

        if db_expenses:
            await repositories.create_expenses_bulk(db, db_expenses)

        # ── Stage 8: Generate Excel ──
        await progress.update("generating_excel", 85, "Generating Excel report...")
        excel_filename = f"expenses_{task.id[:8]}.xlsx"
        excel_path = os.path.join(settings.OUTPUT_DIR, excel_filename)

        task_summary = {
            "total_images": task.total_images,
            "total_chat_messages": task.total_chat_messages,
            "duplicates_removed": duplicates_removed,
        }
        excel_generator.generate_excel(unique_expenses, excel_path, task_summary)

        # ── Complete ──
        await repositories.update_task_status(
            db, task.id, "completed",
            progress=100.0,
            current_stage="completed",
            excel_path=excel_path,
            processed_images=task.processed_images,
            processed_messages=task.processed_messages,
            duplicates_removed=duplicates_removed,
        )
        await progress.update(
            "completed", 100,
            f"Done! {len(unique_expenses)} transactions exported to CSV/Excel"
        )
        logger.info(f"Pipeline complete for task {task.id}: Extracted {len(unique_expenses)} total transactions to CSV/Excel format.")
        print(f"Pipeline complete for task {task.id}: Extracted {len(unique_expenses)} total transactions to CSV/Excel format.")

    except Exception as e:
        logger.error(f"Pipeline failed for task {task.id}: {e}", exc_info=True)
        await repositories.update_task_status(
            db, task.id, "failed",
            error_message=str(e),
            current_stage="failed",
        )
        await progress.update("failed", -1, f"Error: {str(e)}")
        raise


def _merge_ocr_vlm(ocr_result, vlm_result, image_path: str, content_hash: str) -> VerifiedExpense:
    """Merge OCR and VLM results. VLM takes priority when it has corrections."""
    # Start with OCR data, override with VLM where VLM is confident
    amount = vlm_result.amount or ocr_result.amount
    vendor = vlm_result.vendor_name or ocr_result.vendor_name
    date = vlm_result.date or ocr_result.date
    currency = vlm_result.currency or ocr_result.currency

    # Confidence scoring
    base_conf = max(ocr_result.confidence, vlm_result.confidence)
    cross_modal_bonus = 0.0

    if ocr_result.amount and vlm_result.amount:
        if abs(ocr_result.amount - vlm_result.amount) <= 1.0:
            cross_modal_bonus += 0.1  # OCR and VLM agree on amount
    if vlm_result.is_ocr_correct:
        cross_modal_bonus += 0.05  # VLM confirms OCR was correct

    confidence = min(base_conf + cross_modal_bonus, 1.0)

    return VerifiedExpense(
        date=date,
        vendor_name=vendor,
        description=vlm_result.description,
        amount=amount or 0.0,
        currency=currency,
        category=vlm_result.category,
        payment_mode="Digital",
        source_type="receipt_image",
        source_file=Path(image_path).name,
        confidence=confidence,
        ocr_verified=ocr_result.confidence > 0.5,
        vlm_verified=vlm_result.confidence > 0.5,
        raw_ocr=ocr_result.model_dump(),
        raw_vlm=vlm_result.model_dump(),
        corrections=vlm_result.corrections if not vlm_result.is_ocr_correct else None,
        content_hash=content_hash,
    )


def _chat_to_verified(chat_exp: ChatExpense) -> VerifiedExpense:
    """Convert a ChatExpense to VerifiedExpense format."""
    return VerifiedExpense(
        date=chat_exp.timestamp,
        vendor_name=None,
        description=chat_exp.description or chat_exp.message,
        amount=chat_exp.amount,
        currency=chat_exp.currency,
        category="Other",
        payment_mode=chat_exp.payment_mode,
        source_type="chat_message",
        source_file=None,
        sender=chat_exp.sender,
        confidence=chat_exp.confidence,
        ocr_verified=False,
        vlm_verified=False,
        raw_chat=chat_exp.model_dump(),
        content_hash=_compute_text_hash(
            f"{chat_exp.sender}:{chat_exp.timestamp}:{chat_exp.message}"
        ),
    )


def _compute_file_hash(file_path: str) -> str:
    """SHA256 hash of file contents for incremental tracking."""
    hasher = hashlib.sha256()
    with open(file_path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def _compute_text_hash(text: str) -> str:
    """SHA256 hash of text content."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
