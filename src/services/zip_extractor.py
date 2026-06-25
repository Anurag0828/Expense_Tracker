"""
ZIP Extractor Service.

Extracts WhatsApp export ZIP files and identifies images + chat text files.
WhatsApp exports typically contain:
  - _chat.txt (or WhatsApp Chat *.txt)
  - IMG-YYYYMMDD-WAxxxx.jpg (receipt/payment images)
  - Other media files (videos, audio — ignored)
"""

import os
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from src.core.logging_config import get_logger

logger = get_logger(__name__)

# Supported image extensions
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tiff"}


@dataclass
class ZipContents:
    """Result of extracting a WhatsApp ZIP export."""

    extract_dir: str = ""
    chat_file: str | None = None
    image_files: list[str] = field(default_factory=list)
    skipped_files: list[str] = field(default_factory=list)


def extract_whatsapp_zip(zip_path: str, extract_to: str) -> ZipContents:
    """
    Extract a WhatsApp export ZIP and categorize its contents.

    Args:
        zip_path: Path to the ZIP file
        extract_to: Directory to extract into

    Returns:
        ZipContents with paths to chat file and image files
    """
    result = ZipContents(extract_dir=extract_to)
    os.makedirs(extract_to, exist_ok=True)

    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            zf.extractall(extract_to)
            logger.info(f"Extracted ZIP to {extract_to} ({len(zf.namelist())} files)")

            for name in zf.namelist():
                # Skip directories and macOS metadata
                if name.endswith("/") or name.startswith("__MACOSX"):
                    continue

                file_path = os.path.join(extract_to, name)
                ext = Path(name).suffix.lower()

                # Identify chat text file
                if ext == ".txt" and _is_chat_file(name):
                    result.chat_file = file_path
                    logger.info(f"Found chat file: {name}")
                # Identify image files
                elif ext in IMAGE_EXTENSIONS:
                    result.image_files.append(file_path)
                else:
                    result.skipped_files.append(name)

    except zipfile.BadZipFile:
        logger.error(f"Invalid ZIP file: {zip_path}")
        raise ValueError(f"The uploaded file is not a valid ZIP: {zip_path}")

    # Sort images by filename (usually chronological for WhatsApp)
    result.image_files.sort()

    logger.info(
        f"ZIP contents: chat={'yes' if result.chat_file else 'no'}, "
        f"images={len(result.image_files)}, skipped={len(result.skipped_files)}"
    )
    return result


def _is_chat_file(filename: str) -> bool:
    """Check if a file is likely the WhatsApp chat export text file."""
    name_lower = filename.lower()
    return (
        "_chat.txt" in name_lower
        or "whatsapp chat" in name_lower
        or name_lower.endswith("chat.txt")
        or (name_lower.endswith(".txt") and "chat" in name_lower)
    )
