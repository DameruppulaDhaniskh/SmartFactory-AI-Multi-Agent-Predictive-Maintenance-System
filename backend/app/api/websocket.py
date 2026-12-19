"""WebSocket endpoint streaming real-time telemetry, incidents, and events."""

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

router = APIRouter()


@router.websocket("/ws/stream")
async def stream_updates(websocket: WebSocket) -> None:
    """Keep a live dashboard WebSocket open and remove cleanly on disconnect."""
    ws_manager = websocket.app.state.container.ws_manager
    await ws_manager.connect(websocket)
    try:
        # Send an initial acknowledgement so clients know the stream is live.
        await websocket.send_json(
            {
                "type": "connected",
                "data": {"message": "Connected to SmartFactory AI live stream"},
            }
        )
        while True:
            # Keep connection alive; ignore unexpected client messages.
            await websocket.receive_text()
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket)
    except Exception:
        ws_manager.disconnect(websocket)
