"""
Pydantic schemas for expense data flowing through the pipeline.
"""

from typing import Optional

from pydantic import BaseModel


class OCRResult(BaseModel):
    """Output from the OCR service."""

    raw_text: str = ""
    vendor_name: Optional[str] = None
    amount: Optional[float] = None
    currency: str = "INR"
    date: Optional[str] = None
    confidence: float = 0.0
    text_blocks: list[dict] = []


class VLMResult(BaseModel):
    """Output from the VLM verification service."""

    vendor_name: Optional[str] = None
    amount: Optional[float] = None
    currency: str = "INR"
    date: Optional[str] = None
    category: Optional[str] = None
    description: Optional[str] = None
    line_items: list[dict] = []
    is_ocr_correct: bool = True
    corrections: list[dict] = []
    confidence: float = 0.0


class ChatExpense(BaseModel):
    """An expense extracted from a WhatsApp chat message."""

    sender: str = ""
    timestamp: Optional[str] = None
    message: str = ""
    amount: float = 0.0
    currency: str = "INR"
    description: Optional[str] = None
    payment_mode: str = "Cash"
    confidence: float = 0.8


class VerifiedExpense(BaseModel):
    """Final verified expense record after cross-modal verification."""

    date: Optional[str] = None
    vendor_name: Optional[str] = None
    description: Optional[str] = None
    amount: float = 0.0
    currency: str = "INR"
    category: Optional[str] = None
    payment_mode: str = "Digital"
    source_type: str = "receipt_image"
    source_file: Optional[str] = None
    sender: Optional[str] = None
    confidence: float = 0.0
    ocr_verified: bool = False
    vlm_verified: bool = False
    raw_ocr: Optional[dict] = None
    raw_vlm: Optional[dict] = None
    raw_chat: Optional[dict] = None
    corrections: Optional[list[dict]] = None
    content_hash: str = ""


class ExpenseResponse(BaseModel):
    """API response for a single expense."""

    id: str
    date: Optional[str] = None
    vendor_name: Optional[str] = None
    description: Optional[str] = None
    amount: float = 0.0
    currency: str = "INR"
    category: Optional[str] = None
    payment_mode: str = "Digital"
    source_type: str = ""
    confidence: float = 0.0
    is_duplicate: bool = False

    class Config:
        from_attributes = True
