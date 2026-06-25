"""
VLM Service — Meta Llama 3.2 11B Vision via NVIDIA API.

The VLM has two roles:
1. Verify OCR extraction by visually inspecting the receipt image
2. Correct any OCR mistakes (wrong amounts, confused ₹/$ symbols, etc.)

Returns structured JSON with corrected data and a list of what was fixed.
"""

import base64
import json
import re
from pathlib import Path

import httpx

from src.core.config import settings
from src.core.logging_config import get_logger
from src.schemas.expense import OCRResult, VLMResult

logger = get_logger(__name__)


VERIFICATION_PROMPT = """You are an expert financial document analyzer. I have a receipt/payment image that was processed by OCR. I need you to:

1. Look at the image carefully
2. Compare the OCR extraction below with what you actually see in the image
3. Correct any mistakes

OCR Extraction:
- Vendor/Payee: {vendor_name}
- Amount: {amount}
- Currency: {currency}
- Date: {date}

Instructions:
- If the OCR got something wrong (e.g., confused ₹ with a number, wrong amount, wrong vendor name), provide the CORRECT value
- Identify the expense category (Food, Transport, Shopping, Bills, Entertainment, Medical, Education, Other)
- Provide a brief description of the transaction
- If there are line items, list them

IMPORTANT: Respond ONLY with a valid JSON object in this exact format (no other text):
{{
    "vendor_name": "correct vendor name or null",
    "amount": correct_amount_as_number_or_null,
    "currency": "INR or USD",
    "date": "correct date or null",
    "category": "category",
    "description": "brief description",
    "line_items": [{{"item": "description", "price": amount}}],
    "is_ocr_correct": true_or_false,
    "corrections": [{{"field": "field_name", "ocr_value": "what OCR said", "correct_value": "what it should be", "reason": "why"}}],
    "confidence": 0.0_to_1.0
}}"""


DIRECT_EXTRACT_PROMPT = """You are an expert financial document analyzer. Look at this receipt/payment image and extract:

IMPORTANT: Respond ONLY with a valid JSON object in this exact format (no other text):
{{
    "vendor_name": "vendor or payee name",
    "amount": total_amount_as_number,
    "currency": "INR or USD",
    "date": "date of transaction",
    "category": "Food/Transport/Shopping/Bills/Entertainment/Medical/Education/Other",
    "description": "brief description of transaction",
    "line_items": [{{"item": "description", "price": amount}}],
    "is_ocr_correct": true,
    "corrections": [],
    "confidence": 0.0_to_1.0
}}"""


async def verify_ocr_result(
    image_path: str,
    ocr_result: OCRResult,
) -> VLMResult:
    """
    Send receipt image + OCR result to VLM for verification and correction.

    Args:
        image_path: Path to the receipt image
        ocr_result: The OCR extraction to verify

    Returns:
        VLMResult with verified/corrected data
    """
    # Build the verification prompt with OCR data
    prompt = VERIFICATION_PROMPT.format(
        vendor_name=ocr_result.vendor_name or "not detected",
        amount=ocr_result.amount or "not detected",
        currency=ocr_result.currency,
        date=ocr_result.date or "not detected",
    )

    return await _call_vlm(image_path, prompt)


async def extract_from_image(image_path: str) -> VLMResult:
    """
    Directly extract expense data from an image using VLM (no prior OCR).
    Used as fallback when OCR fails.
    """
    return await _call_vlm(image_path, DIRECT_EXTRACT_PROMPT)


async def _call_vlm(image_path: str, prompt: str) -> VLMResult:
    """Make the actual API call to NVIDIA VLM endpoint."""

    # Encode image
    image_bytes = Path(image_path).read_bytes()
    image_b64 = base64.b64encode(image_bytes).decode()

    ext = Path(image_path).suffix.lower()
    mime_map = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}
    mime_type = mime_map.get(ext, "image/jpeg")

    headers = {
        "Authorization": f"Bearer {settings.NVIDIA_VLM_API_KEY}",
        "Accept": "application/json",
    }

    payload = {
        "model": settings.NVIDIA_VLM_MODEL,
        "messages": [
            {
                "role": "user",
                "content": [
                    {
                        "type": "image_url",
                        "image_url": {
                            "url": f"data:{mime_type};base64,{image_b64}",
                        },
                    },
                    {
                        "type": "text",
                        "text": prompt,
                    },
                ],
            }
        ],
        "max_tokens": 1024,
        "temperature": 0.1,  # Low temperature for factual extraction
        "top_p": 0.9,
        "stream": False,
    }

    try:
        async with httpx.AsyncClient(timeout=120.0) as client:
            response = await client.post(
                settings.NVIDIA_VLM_URL,
                headers=headers,
                json=payload,
            )
            response.raise_for_status()
            data = response.json()

        # Parse VLM response
        content = data["choices"][0]["message"]["content"]
        result = _parse_vlm_response(content)

        logger.info(
            f"VLM result: vendor={result.vendor_name}, amount={result.amount}, "
            f"correct={result.is_ocr_correct}, confidence={result.confidence:.2f}"
        )
        return result

    except httpx.HTTPStatusError as e:
        logger.error(f"NVIDIA VLM API error: {e.response.status_code} — {e.response.text}")
        return VLMResult(confidence=0.0)
    except Exception as e:
        logger.error(f"VLM processing failed for {image_path}: {e}")
        return VLMResult(confidence=0.0)


def _parse_vlm_response(content: str) -> VLMResult:
    """Parse the VLM's JSON response into a VLMResult."""
    try:
        # Try to extract JSON from the response (VLM might add extra text)
        json_match = re.search(r'\{[\s\S]*\}', content)
        if json_match:
            parsed = json.loads(json_match.group())
        else:
            parsed = json.loads(content)

        return VLMResult(
            vendor_name=parsed.get("vendor_name"),
            amount=_safe_float(parsed.get("amount")),
            currency=parsed.get("currency", "INR"),
            date=parsed.get("date"),
            category=parsed.get("category"),
            description=parsed.get("description"),
            line_items=parsed.get("line_items", []),
            is_ocr_correct=parsed.get("is_ocr_correct", True),
            corrections=parsed.get("corrections", []),
            confidence=_safe_float(parsed.get("confidence", 0.7)),
        )
    except (json.JSONDecodeError, KeyError, TypeError) as e:
        logger.warning(f"Failed to parse VLM JSON response: {e}. Raw: {content[:200]}")
        # Try to extract any useful data from non-JSON response
        return _fallback_parse(content)


def _fallback_parse(content: str) -> VLMResult:
    """Attempt to extract data from a non-JSON VLM response."""
    result = VLMResult(confidence=0.3)

    # Try to find amount
    amount_match = re.search(r'(?:amount|total)[:\s]*[₹$]?\s*([\d,]+\.?\d*)', content, re.IGNORECASE)
    if amount_match:
        result.amount = _safe_float(amount_match.group(1).replace(",", ""))

    return result


def _safe_float(value) -> float | None:
    """Safely convert a value to float."""
    if value is None:
        return None
    try:
        if isinstance(value, str):
            value = value.replace(",", "").strip()
        return float(value)
    except (ValueError, TypeError):
        return None
