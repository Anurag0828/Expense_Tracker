"""
Google Drive Service — Handles listing and downloading files from public Google Drive folders.
"""

import json
import re
import itertools
from datetime import datetime
from pathlib import Path
import httpx
import gdown

from src.core.config import settings
from src.core.logging_config import get_logger

logger = get_logger(__name__)


def extract_folder_id(url: str) -> str:
    """Extract Google Drive folder ID from URL."""
    # Matches /folders/ID or /open?id=ID
    match = re.search(r"/folders/([a-zA-Z0-9-_]+)", url)
    if match:
        return match.group(1)
    
    match_query = re.search(r"[?&]id=([a-zA-Z0-9-_]+)", url)
    if match_query:
        return match_query.group(1)
        
    return url.split("/")[-1].split("?")[0]


async def list_files_in_public_folder(folder_url: str) -> list[dict]:
    """
    Scrape public Google Drive folder page to list files without credentials.
    Reuses the same method as gdown to parse public folder metadata.
    """
    if not folder_url:
        logger.error("Google Drive folder URL is empty")
        return []

    # Ensure English UI to parse consistently if needed
    fetch_url = folder_url
    if "?" in fetch_url:
        fetch_url += "&hl=en"
    else:
        fetch_url += "?hl=en"

    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    }

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.get(fetch_url, headers=headers, follow_redirects=True)
            response.raise_for_status()
            html_content = response.text

        # Find script tag containing _DRIVE_ivd
        encoded_data = None
        # Simple string/regex search for speed and simplicity
        match = re.search(r"window\['_DRIVE_ivd'\]\s*=\s*'((?:[^'\\]|\\.)*)'", html_content)
        if not match:
            # Fallback regex matching standard script format
            match = re.search(r"'_DRIVE_ivd'\s*,\s*'((?:[^'\\]|\\.)*)'", html_content)
            
        if match:
            encoded_data = match.group(1)
        else:
            # Try parsing with BeautifulSoup as gdown does
            import bs4
            soup = bs4.BeautifulSoup(html_content, "html.parser")
            for script in soup.select("script"):
                inner = script.decode_contents()
                if "_DRIVE_ivd" in inner:
                    regex_iter = re.compile(r"'((?:[^'\\]|\\.)*)'").finditer(inner)
                    try:
                        encoded_data = next(itertools.islice(regex_iter, 1, None)).group(1)
                    except StopIteration:
                        pass
                    break

        if not encoded_data:
            logger.error("Could not locate window['_DRIVE_ivd'] payload in folder HTML")
            return []

        # Decode the unicode escape encoding
        decoded = encoded_data.encode("utf-8").decode("unicode_escape")
        folder_arr = json.loads(decoded)
        folder_contents = [] if not folder_arr or folder_arr[0] is None else folder_arr[0]

        files = []
        for item in folder_contents:
            # folder_contents format per item:
            # [0]: File ID
            # [2]: Name
            # [3]: MimeType
            # [9]: Modified timestamp in ms
            # [13]: Size in bytes
            if len(item) < 4:
                continue

            file_id = item[0]
            name = item[2].encode("raw_unicode_escape").decode("utf-8") if isinstance(item[2], str) else str(item[2])
            mime_type = item[3]
            
            # Extract modified time
            mtime_ms = item[9] if len(item) > 9 and isinstance(item[9], (int, float)) else None
            modified_at = ""
            formatted_date = ""
            if mtime_ms:
                dt = datetime.fromtimestamp(mtime_ms / 1000.0)
                modified_at = dt.isoformat() + "Z"
                formatted_date = dt.strftime("%Y-%m-%d %H:%M")

            size = item[13] if len(item) > 13 and isinstance(item[13], (int, float)) else 0

            # Only include ZIP archives
            is_zip = mime_type in ("application/zip", "application/x-zip-compressed") or name.lower().endswith(".zip")
            
            if is_zip:
                files.append({
                    "id": file_id,
                    "name": name,
                    "mime_type": mime_type,
                    "size": size,
                    "modified_at": modified_at,
                    "formatted_date": formatted_date,
                })

        logger.info(f"Listed {len(files)} zip files in Google Drive folder")
        return files

    except Exception as e:
        logger.error(f"Failed to list files in Google Drive folder: {e}", exc_info=True)
        return []


def download_file_from_gdrive(file_id: str, output_path: str) -> bool:
    """
    Download a single file from Google Drive by ID.
    Saves to the target path.
    """
    try:
        logger.info(f"Downloading file ID {file_id} from Google Drive to {output_path}...")
        # Create parent directories if they don't exist
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        
        # Use gdown to download
        downloaded_path = gdown.download(id=file_id, output=output_path, quiet=True)
        if downloaded_path:
            logger.info(f"Download complete: {downloaded_path}")
            return True
        else:
            logger.error("gdown returned None during download")
            return False
    except Exception as e:
        logger.error(f"gdown failed to download file ID {file_id}: {e}", exc_info=True)
        return False
