"""
Progress Tracker — In-memory progress tracking with WebSocket broadcast.

Tracks pipeline progress stages and pushes real-time updates
to connected WebSocket clients.
"""

import asyncio
import json
from collections import defaultdict
from dataclasses import dataclass, field

from src.core.logging_config import get_logger

logger = get_logger(__name__)


# Global store of active WebSocket connections per task
_ws_connections: dict[str, list] = defaultdict(list)

# Global store of latest progress per task
_task_progress: dict[str, dict] = {}


@dataclass
class ProgressTracker:
    """Tracks and broadcasts progress for a single processing task."""

    task_id: str

    async def update(
        self,
        stage: str,
        progress: float,
        message: str,
        current: int = 0,
        total: int = 0,
    ) -> None:
        """Update progress and broadcast to all WebSocket listeners."""
        update = {
            "task_id": self.task_id,
            "stage": stage,
            "progress": round(progress, 1),
            "message": message,
            "current": current,
            "total": total,
        }

        # Store latest progress
        _task_progress[self.task_id] = update

        # Broadcast to all connected WebSocket clients
        connections = _ws_connections.get(self.task_id, [])
        dead_connections = []

        for ws in connections:
            try:
                await ws.send_text(json.dumps(update))
            except Exception:
                dead_connections.append(ws)

        # Clean up dead connections
        for ws in dead_connections:
            connections.remove(ws)

        logger.debug(f"Progress [{self.task_id[:8]}]: {stage} {progress:.0f}% — {message}")


def register_ws(task_id: str, websocket) -> None:
    """Register a WebSocket connection for a task."""
    _ws_connections[task_id].append(websocket)


def unregister_ws(task_id: str, websocket) -> None:
    """Unregister a WebSocket connection."""
    if task_id in _ws_connections and websocket in _ws_connections[task_id]:
        _ws_connections[task_id].remove(websocket)


def get_latest_progress(task_id: str) -> dict | None:
    """Get the latest progress update for a task."""
    return _task_progress.get(task_id)


def cleanup_task(task_id: str) -> None:
    """Clean up progress data for a completed task."""
    _task_progress.pop(task_id, None)
    _ws_connections.pop(task_id, None)
