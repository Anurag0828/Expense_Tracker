"""
Application configuration using Pydantic Settings.
Loads from .env file and environment variables.
"""

from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables / .env file."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- NVIDIA API ---
    NVIDIA_OCR_API_KEY: str = ""
    NVIDIA_VLM_API_KEY: str = ""
    NVIDIA_OCR_URL: str = "https://ai.api.nvidia.com/v1/cv/nvidia/nemotron-ocr-v2"
    NVIDIA_VLM_URL: str = "https://integrate.api.nvidia.com/v1/chat/completions"
    NVIDIA_VLM_MODEL: str = "meta/llama-3.2-11b-vision-instruct"

    # --- Google Drive ---
    GDRIVE_FOLDER_URL: str = ""

    # --- Database ---
    DATABASE_URL: str = "sqlite+aiosqlite:///./expense_pipeline.db"

    # --- File Storage ---
    UPLOAD_DIR: str = "uploads"
    OUTPUT_DIR: str = "outputs"
    MAX_FILE_SIZE_MB: int = 100

    # --- Processing ---
    CONFIDENCE_THRESHOLD: float = 0.75
    DEDUP_AMOUNT_TOLERANCE: float = 1.0
    DEDUP_TIME_WINDOW_HOURS: int = 24
    DEDUP_VENDOR_SIMILARITY: float = 0.85

    # --- Server ---
    HOST: str = "0.0.0.0"
    PORT: int = 8000
    DEBUG: bool = True

    @property
    def upload_path(self) -> Path:
        """Resolved upload directory path."""
        p = Path(self.UPLOAD_DIR)
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def output_path(self) -> Path:
        """Resolved output directory path."""
        p = Path(self.OUTPUT_DIR)
        p.mkdir(parents=True, exist_ok=True)
        return p


# Singleton instance
settings = Settings()
