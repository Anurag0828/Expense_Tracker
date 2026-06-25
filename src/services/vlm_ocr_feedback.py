"""
VLM → OCR Feedback Loop.

When the VLM corrects an OCR mistake, the correction is stored
so that OCR can proactively apply it to future images.
Over time, the OCR self-corrects without needing VLM.
"""

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.logging_config import get_logger
from src.db import repositories
from src.schemas.expense import OCRResult, VLMResult

logger = get_logger(__name__)


async def process_corrections(
    db: AsyncSession,
    ocr_result: OCRResult,
    vlm_result: VLMResult,
) -> None:
    """
    Compare OCR and VLM outputs. If VLM corrected something,
    store the correction pattern for future OCR runs.
    """
    if vlm_result.is_ocr_correct:
        return

    for correction in vlm_result.corrections:
        field_name = correction.get("field", "")
        ocr_value = str(correction.get("ocr_value", ""))
        correct_value = str(correction.get("correct_value", ""))
        reason = correction.get("reason", "")

        if not ocr_value or not correct_value or ocr_value == correct_value:
            continue

        logger.info(
            f"VLM correction: {field_name} '{ocr_value}' → '{correct_value}' ({reason})"
        )

        await repositories.add_ocr_correction(
            db=db,
            ocr_text=ocr_value,
            corrected_text=correct_value,
            field_name=field_name,
            context=reason,
        )

    # Also check for field-level corrections (amount, vendor, date)
    if ocr_result.amount and vlm_result.amount:
        if ocr_result.amount != vlm_result.amount:
            await repositories.add_ocr_correction(
                db=db,
                ocr_text=str(ocr_result.amount),
                corrected_text=str(vlm_result.amount),
                field_name="amount",
                context=f"OCR amount {ocr_result.amount} corrected to {vlm_result.amount}",
            )

    if ocr_result.vendor_name and vlm_result.vendor_name:
        if ocr_result.vendor_name.lower() != vlm_result.vendor_name.lower():
            await repositories.add_ocr_correction(
                db=db,
                ocr_text=ocr_result.vendor_name,
                corrected_text=vlm_result.vendor_name,
                field_name="vendor_name",
                context=f"OCR vendor '{ocr_result.vendor_name}' corrected to '{vlm_result.vendor_name}'",
            )


async def get_correction_patterns(db: AsyncSession) -> list[dict]:
    """
    Load all known correction patterns from the database.
    These are applied to OCR output before further processing.
    """
    corrections = await repositories.get_ocr_corrections(db)
    return [
        {
            "ocr_text": c.ocr_text,
            "corrected_text": c.corrected_text,
            "field_name": c.field_name,
            "occurrences": c.occurrences,
        }
        for c in corrections
    ]
