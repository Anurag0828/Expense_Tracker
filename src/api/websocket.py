"""
WebSocket endpoint for real-time progress tracking.
"""

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from src.core.logging_config import get_logger
from src.utils.progress import register_ws, unregister_ws, get_latest_progress

logger = get_logger(__name__)

router = APIRouter()


@router.websocket("/ws/progress/{task_id}")
async def progress_websocket(websocket: WebSocket, task_id: str):
    """
    WebSocket endpoint for real-time progress updates.
    Clients connect with: ws://host:port/ws/progress/{task_id}
    """
    await websocket.accept()
    register_ws(task_id, websocket)
    logger.info(f"WebSocket connected for task {task_id[:8]}")

    try:
        # Send latest progress immediately on connect
        latest = get_latest_progress(task_id)
        if latest:
            import json
            await websocket.send_text(json.dumps(latest))

        # Keep connection alive until client disconnects
        while True:
            # Wait for messages from client (keepalive/ping)
            data = await websocket.receive_text()
            # Client can send "ping" for keepalive
            if data == "ping":
                await websocket.send_text("pong")

    except WebSocketDisconnect:
        logger.info(f"WebSocket disconnected for task {task_id[:8]}")
    finally:
        unregister_ws(task_id, websocket)
