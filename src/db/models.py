"""
SQLAlchemy ORM models for the expense pipeline.

Tables:
  - processing_tasks: Tracks ZIP processing jobs
  - expenses: Extracted and verified expense records
  - processed_items: Incremental processing index (prevents reprocessing)
  - ocr_corrections: VLM→OCR feedback loop pattern store
"""

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    JSON,
)
from sqlalchemy.orm import DeclarativeBase, relationship


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _new_id() -> str:
    return str(uuid.uuid4())


class Base(DeclarativeBase):
    pass


class ProcessingTask(Base):
    """A ZIP processing job submitted by the user."""

    __tablename__ = "processing_tasks"

    id = Column(String, primary_key=True, default=_new_id)
    status = Column(String, default="queued")  # queued | processing | completed | failed
    file_name = Column(String, nullable=False)
    file_path = Column(String, nullable=False)
    total_images = Column(Integer, default=0)
    total_chat_messages = Column(Integer, default=0)
    processed_images = Column(Integer, default=0)
    processed_messages = Column(Integer, default=0)
    duplicates_removed = Column(Integer, default=0)
    error_message = Column(Text, nullable=True)
    excel_path = Column(String, nullable=True)
    progress = Column(Float, default=0.0)
    current_stage = Column(String, default="queued")
    created_at = Column(DateTime, default=_utcnow)
    updated_at = Column(DateTime, default=_utcnow, onupdate=_utcnow)

    # Relationships
    expenses = relationship("Expense", back_populates="task", cascade="all, delete-orphan")


class Expense(Base):
    """A single extracted expense/transaction record."""

    __tablename__ = "expenses"

    id = Column(String, primary_key=True, default=_new_id)
    task_id = Column(String, ForeignKey("processing_tasks.id"), nullable=False)

    # Core fields
    date = Column(String, nullable=True)
    vendor_name = Column(String, nullable=True)
    description = Column(Text, nullable=True)
    amount = Column(Float, nullable=False)
    currency = Column(String, default="INR")
    category = Column(String, nullable=True)
    payment_mode = Column(String, default="Digital")  # Cash | Digital | UPI

    # Source tracking
    source_type = Column(String, nullable=False)  # receipt_image | chat_message
    source_file = Column(String, nullable=True)
    sender = Column(String, nullable=True)

    # AI confidence & verification
    confidence = Column(Float, default=0.0)
    ocr_verified = Column(Boolean, default=False)
    vlm_verified = Column(Boolean, default=False)
    is_duplicate = Column(Boolean, default=False)
    duplicate_of = Column(String, nullable=True)

    # Raw AI outputs (stored as JSON for debugging)
    raw_ocr = Column(JSON, nullable=True)
    raw_vlm = Column(JSON, nullable=True)
    raw_chat = Column(JSON, nullable=True)
    corrections = Column(JSON, nullable=True)  # What VLM corrected

    created_at = Column(DateTime, default=_utcnow)

    # Relationships
    task = relationship("ProcessingTask", back_populates="expenses")


class ProcessedItem(Base):
    """
    Tracks already-processed items for incremental processing.
    Each message or image gets a content hash. On subsequent ZIPs
    containing the same data, these items are skipped.
    """

    __tablename__ = "processed_items"

    id = Column(String, primary_key=True, default=_new_id)
    content_hash = Column(String, unique=True, nullable=False, index=True)
    item_type = Column(String, nullable=False)  # image | chat_message
    source_file = Column(String, nullable=True)
    original_filename = Column(String, nullable=True)
    processed_at = Column(DateTime, default=_utcnow)
    task_id = Column(String, nullable=True)  # Which task first processed this


class OCRCorrection(Base):
    """
    VLM→OCR feedback store. Records patterns that OCR got wrong
    and VLM corrected, so OCR can apply these corrections proactively.
    """

    __tablename__ = "ocr_corrections"

    id = Column(String, primary_key=True, default=_new_id)
    ocr_text = Column(String, nullable=False)       # What OCR produced
    corrected_text = Column(String, nullable=False)  # What VLM corrected it to
    field_name = Column(String, nullable=False)       # amount | vendor | date
    context = Column(Text, nullable=True)             # Surrounding text for context
    occurrences = Column(Integer, default=1)          # How many times this pattern appeared
    created_at = Column(DateTime, default=_utcnow)
    updated_at = Column(DateTime, default=_utcnow, onupdate=_utcnow)
