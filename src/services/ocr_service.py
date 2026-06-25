"""
OCR Service — NVIDIA Nemotron OCR v2 API wrapper.

Sends receipt/payment images to NVIDIA's OCR API and extracts
text content. Applies known corrections from the VLM feedback store.
"""

import base64
import json
import re
from pathlib import Path

import httpx

from src.core.config import settings
from src.core.logging_config import get_logger
from src.schemas.expense import OCRResult

logger = get_logger(__name__)

# Max base64 size for direct API (180KB). Larger images are resized first.
MAX_B64_SIZE = 180_000


async def extract_text_from_image(
    image_path: str,
    corrections: list[dict] | None = None,
) -> OCRResult:
    """
    Run NVIDIA Nemotron OCR v2 on an image and extract structured text.

    Args:
        image_path: Path to the image file
        corrections: Known OCR correction patterns from VLM feedback

    Returns:
        OCRResult with extracted text, amount, vendor, date, and confidence
    """
    # Read and encode image
    image_bytes = Path(image_path).read_bytes()
    image_b64 = base64.b64encode(image_bytes).decode()

    # Determine MIME type
    ext = Path(image_path).suffix.lower()
    mime_map = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}
    mime_type = mime_map.get(ext, "image/jpeg")

    # If image is too large, we'll still send it — NVIDIA API handles reasonable sizes
    if len(image_b64) > MAX_B64_SIZE:
        logger.warning(f"Image {image_path} is large ({len(image_b64)} chars). May need resizing.")

    headers = {
        "Authorization": f"Bearer {settings.NVIDIA_OCR_API_KEY}",
        "Accept": "application/json",
    }

    payload = {
        "input": [
            {
                "type": "image_url",
                "url": f"data:{mime_type};base64,{image_b64}",
            }
        ]
    }

    try:
        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.post(
                settings.NVIDIA_OCR_URL,
                headers=headers,
                json=payload,
            )
            response.raise_for_status()
            data = response.json()

        # Extract raw text from response
        raw_text = _extract_raw_text(data)

        # Apply known corrections from VLM feedback
        if corrections:
            raw_text = _apply_corrections(raw_text, corrections)

        # Parse structured fields from raw text
        result = _parse_ocr_text(raw_text)
        result.raw_text = raw_text
        result.confidence = _estimate_confidence(data)

        logger.info(
            f"OCR extracted: vendor={result.vendor_name}, "
            f"amount={result.amount}, confidence={result.confidence:.2f}"
        )
        return result

    except httpx.HTTPStatusError as e:
        logger.error(f"NVIDIA OCR API error: {e.response.status_code} — {e.response.text}")
        return OCRResult(raw_text="", confidence=0.0)
    except Exception as e:
        logger.error(f"OCR extraction failed for {image_path}: {e}")
        return OCRResult(raw_text="", confidence=0.0)


def _extract_raw_text(api_response: dict) -> str:
    """Extract raw text string from NVIDIA OCR API response."""
    try:
        # Nemotron OCR v2 response format
        if "choices" in api_response:
            return api_response["choices"][0]["message"]["content"]
        if "data" in api_response:
            texts = []
            for item in api_response["data"]:
                if "content" in item:
                    texts.append(item["content"])
                elif "text" in item:
                    texts.append(item["text"])
            return "\n".join(texts)
        # Fallback — try to get any text content
        return json.dumps(api_response)
    except (KeyError, IndexError, TypeError):
        return str(api_response)


def _parse_ocr_text(text: str) -> OCRResult:
    """Extract structured fields (amount, vendor, date) from raw OCR text."""
    result = OCRResult()

    if not text:
        return result

    # ── Extract amount ──
    # Match patterns like: ₹500, Rs. 1,234.56, INR 500, $50.00, 500.00, Total: 500
    amount_patterns = [
        r'(?:total|amount|grand\s*total|net\s*amount|paid|balance)[:\s]*[₹$]?\s*([\d,]+\.?\d*)',
        r'[₹]\s*([\d,]+\.?\d*)',
        r'(?:Rs\.?|INR|USD)\s*([\d,]+\.?\d*)',
        r'\$\s*([\d,]+\.?\d*)',
        r'(?:total|amount|paid)[:\s]*([\d,]+\.?\d*)',
    ]

    for pattern in amount_patterns:
        matches = re.findall(pattern, text, re.IGNORECASE)
        if matches:
            # Take the last/largest match (usually the total)
            amounts = []
            for m in matches:
                try:
                    amounts.append(float(m.replace(",", "")))
                except ValueError:
                    continue
            if amounts:
                result.amount = max(amounts)
                break

    # ── Extract currency ──
    if "₹" in text or "rs" in text.lower() or "inr" in text.lower():
        result.currency = "INR"
    elif "$" in text or "usd" in text.lower():
        result.currency = "USD"

    # ── Extract date ──
    date_patterns = [
        r'(\d{1,2}[/-]\d{1,2}[/-]\d{2,4})',
        r'(\d{1,2}\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\w*\s+\d{2,4})',
        r'(\d{4}[/-]\d{1,2}[/-]\d{1,2})',
    ]
    for pattern in date_patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            result.date = match.group(1).strip()
            break

    # ── Extract vendor name ──
    # Usually the first non-empty, non-date, non-amount line
    lines = [l.strip() for l in text.split("\n") if l.strip()]
    for line in lines[:5]:  # Check first 5 lines
        line_clean = line.strip()
        # Skip lines that are mostly numbers/dates/amounts
        if re.match(r'^[\d₹$.,/\-\s:]+$', line_clean):
            continue
        if len(line_clean) > 3 and not line_clean.lower().startswith(("date", "time", "total", "amount")):
            result.vendor_name = line_clean[:100]  # Cap at 100 chars
            break

    return result


def _apply_corrections(text: str, corrections: list[dict]) -> str:
    """Apply known OCR correction patterns from VLM feedback."""
    for correction in corrections:
        ocr_text = correction.get("ocr_text", "")
        corrected = correction.get("corrected_text", "")
        if ocr_text and corrected and ocr_text in text:
            text = text.replace(ocr_text, corrected)
            logger.debug(f"Applied OCR correction: '{ocr_text}' → '{corrected}'")
    return text


def _estimate_confidence(api_response: dict) -> float:
    """Estimate OCR confidence from API response metadata."""
    try:
        # Try to extract confidence from response
        if "confidence" in api_response:
            return float(api_response["confidence"])
        # Default reasonable confidence for successful API calls
        return 0.7
    except (ValueError, TypeError):
        return 0.5
