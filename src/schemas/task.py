"""
Pydantic schemas for task status tracking.
"""

from datetime import datetime
from typing import Optional

from pydantic import BaseModel


class TaskResponse(BaseModel):
    """Response model for task status queries."""

    id: str
    status: str
    file_name: str
    total_images: int = 0
    total_chat_messages: int = 0
    processed_images: int = 0
    processed_messages: int = 0
    duplicates_removed: int = 0
    progress: float = 0.0
    current_stage: str = "queued"
    error_message: Optional[str] = None
    excel_path: Optional[str] = None
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class ProgressUpdate(BaseModel):
    """WebSocket progress update message."""

    task_id: str
    stage: str
    progress: float
    message: str
    current: int = 0
    total: int = 0
