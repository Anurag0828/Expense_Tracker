"""
Main API router — aggregates all endpoint routers.
"""

from fastapi import APIRouter

from src.api import upload, tasks, download, websocket, gdrive

api_router = APIRouter()

# REST endpoints
api_router.include_router(upload.router)
api_router.include_router(tasks.router)
api_router.include_router(download.router)
api_router.include_router(gdrive.router)

# WebSocket endpoint
api_router.include_router(websocket.router)

