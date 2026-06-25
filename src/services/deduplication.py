"""
Deduplication Engine.

Prevents duplicate transactions by detecting:
1. Same receipt photographed multiple times (image hash)
2. Same amount + vendor within a time window
3. Chat message that matches a receipt (cross-modal dedup)
"""

from datetime import datetime, timedelta
from pathlib import Path

import imagehash
from PIL import Image
from rapidfuzz import fuzz

from src.core.config import settings
from src.core.logging_config import get_logger
from src.schemas.expense import VerifiedExpense

logger = get_logger(__name__)


def deduplicate_expenses(expenses: list[VerifiedExpense]) -> list[VerifiedExpense]:
    """
    Remove duplicate expenses from the list.

    Uses multi-signal matching:
    1. Image perceptual hash similarity
    2. Amount match within tolerance
    3. Vendor fuzzy string match
    4. Temporal proximity (within time window)

    Returns:
        List of expenses with duplicates marked (is_duplicate flag not set here,
        but duplicate items are removed from the returned list).
    """
    if not expenses:
        return []

    unique: list[VerifiedExpense] = []
    duplicates_found = 0

    for expense in expenses:
        is_dup = False

        for existing in unique:
            if _is_duplicate(expense, existing):
                is_dup = True
                duplicates_found += 1
                logger.debug(
                    f"Duplicate found: {expense.amount} {expense.currency} "
                    f"({expense.vendor_name}) ← matches → "
                    f"{existing.amount} {existing.currency} ({existing.vendor_name})"
                )
                break

        if not is_dup:
            unique.append(expense)

    logger.info(f"Deduplication: {len(expenses)} → {len(unique)} ({duplicates_found} duplicates removed)")
    return unique


def compute_image_hash(image_path: str) -> str:
    """Compute perceptual hash of an image for duplicate detection."""
    try:
        img = Image.open(image_path)
        phash = imagehash.phash(img)
        return str(phash)
    except Exception as e:
        logger.warning(f"Could not compute image hash for {image_path}: {e}")
        return ""


def _is_duplicate(a: VerifiedExpense, b: VerifiedExpense) -> bool:
    """
    Check if two expenses are likely duplicates.
    Uses a scoring system — if enough signals match, it's a duplicate.
    """
    score = 0.0
    total_weight = 0.0

    # ── Signal 1: Amount match (weight: 0.4) ──
    if a.amount and b.amount and a.amount > 0 and b.amount > 0:
        total_weight += 0.4
        amount_diff = abs(a.amount - b.amount)
        if amount_diff <= settings.DEDUP_AMOUNT_TOLERANCE:
            score += 0.4

    # ── Signal 2: Vendor match (weight: 0.3) ──
    if a.vendor_name and b.vendor_name:
        total_weight += 0.3
        similarity = fuzz.ratio(
            a.vendor_name.lower().strip(),
            b.vendor_name.lower().strip(),
        ) / 100.0
        if similarity >= settings.DEDUP_VENDOR_SIMILARITY:
            score += 0.3

    # ── Signal 3: Date proximity (weight: 0.2) ──
    if a.date and b.date:
        total_weight += 0.2
        try:
            date_a = _parse_date(a.date)
            date_b = _parse_date(b.date)
            if date_a and date_b:
                time_diff = abs((date_a - date_b).total_seconds())
                window = settings.DEDUP_TIME_WINDOW_HOURS * 3600
                if time_diff <= window:
                    score += 0.2
        except Exception:
            pass

    # ── Signal 4: Same source file (weight: 0.1) ──
    if a.source_file and b.source_file and a.source_file == b.source_file:
        score += 0.1
        total_weight += 0.1

    # ── Signal 5: Cross-modal match (receipt + chat for same transaction) ──
    if a.source_type != b.source_type:
        # Different sources but same amount → likely same transaction
        if a.amount and b.amount and abs(a.amount - b.amount) <= settings.DEDUP_AMOUNT_TOLERANCE:
            score += 0.15
            total_weight += 0.15

    # Decision: if score exceeds 60% of total weight, it's a duplicate
    if total_weight > 0 and (score / total_weight) >= 0.6:
        return True

    # Also check image hash if both are receipt images
    if a.content_hash and b.content_hash and a.content_hash == b.content_hash:
        return True

    return False


def _parse_date(date_str: str) -> datetime | None:
    """Try to parse a date string into a datetime object."""
    formats = [
        "%d/%m/%Y", "%d/%m/%y",
        "%m/%d/%Y", "%m/%d/%y",
        "%Y-%m-%d", "%Y/%m/%d",
        "%d-%m-%Y", "%d-%m-%y",
        "%d %b %Y", "%d %B %Y",
    ]
    for fmt in formats:
        try:
            return datetime.strptime(date_str.strip(), fmt)
        except ValueError:
            continue
    return None
