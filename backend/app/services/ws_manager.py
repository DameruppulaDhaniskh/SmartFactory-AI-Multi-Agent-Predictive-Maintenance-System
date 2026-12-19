"""Lightweight WebSocket connection manager for live dashboard updates."""

from typing import Any

from fastapi import WebSocket

from app.core.logging import get_logger
from app.schemas.events import WorkflowEvent
from app.schemas.incidents import Incident
from app.schemas.telemetry import SensorReading

logger = get_logger(__name__)


class ConnectionManager:
    """Tracks active WebSocket clients and broadcasts JSON payloads safely."""

    def __init__(self) -> None:
        self._active: list[WebSocket] = []

    @property
    def connection_count(self) -> int:
        return len(self._active)

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        self._active.append(websocket)
        logger.info("WebSocket client connected (total=%d)", len(self._active))

    def disconnect(self, websocket: WebSocket) -> None:
        if websocket in self._active:
            self._active.remove(websocket)
            logger.info("WebSocket client disconnected (total=%d)", len(self._active))

    async def broadcast_json(self, message: dict[str, Any]) -> None:
        """Send a JSON message to all connected clients, dropping dead sockets."""
        disconnected: list[WebSocket] = []
        for connection in list(self._active):
            try:
                await connection.send_json(message)
            except Exception as exc:
                logger.debug("Removing disconnected WebSocket client: %s", exc)
                disconnected.append(connection)

        for connection in disconnected:
            self.disconnect(connection)

    async def broadcast_reading(self, reading: SensorReading) -> None:
        await self.broadcast_json(
            {"type": "reading", "data": reading.model_dump(mode="json")}
        )

    async def broadcast_incident(self, incident: Incident) -> None:
        await self.broadcast_json(
            {"type": "incident", "data": incident.model_dump(mode="json")}
        )

    async def broadcast_event(self, event: WorkflowEvent) -> None:
        await self.broadcast_json(
            {"type": "event", "data": event.model_dump(mode="json")}
        )
