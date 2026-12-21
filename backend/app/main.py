"""FastAPI entry point for SmartFactory AI."""

import asyncio
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pymongo import MongoClient

from app.agents.decision import DecisionAgent
from app.agents.execution import ExecutionAgent
from app.agents.monitoring import MonitoringAgent
from app.agents.predictive import ChatModelProvider, PredictiveAgent
from app.api.routes import router as api_router
from app.api.websocket import router as ws_router
from app.core.config import Settings, get_settings
from app.core.logging import configure_logging, get_logger
from app.db.mongo import (
    create_mongo_client,
    ensure_indexes,
    get_database,
    ping_database,
)
from app.db.repositories import (
    IncidentRepository,
    ReadingRepository,
    WorkflowEventRepository,
)
from app.orchestrator.workflow import WorkflowOrchestrator
from app.schemas.events import WorkflowEvent
from app.schemas.incidents import (
    AnomalyType,
    HumanApprovalDecision,
    Incident,
    IncidentStatus,
    Severity,
)
from app.schemas.telemetry import SensorReading
from app.services.dedup import IncidentDeduplicator
from app.services.llm_client import NemotronClient
from app.services.ws_manager import ConnectionManager
from app.simulation.simulator import SensorSimulator

logger = get_logger(__name__)


# --- Lightweight in-memory fallback repositories for Mongo-free local demos ---


class _MemoryReadingRepository:
    def __init__(self) -> None:
        self._items: list[SensorReading] = []

    def save(self, reading: SensorReading) -> SensorReading:
        self._items.append(reading)
        return reading

    def list_recent(
        self,
        *,
        machine_id: str | None = None,
        limit: int = 50,
    ) -> list[SensorReading]:
        filtered = [
            item
            for item in self._items
            if machine_id is None or item.machine_id == machine_id
        ]
        filtered.sort(key=lambda item: item.timestamp, reverse=True)
        return filtered[:limit]


class _MemoryIncidentRepository:
    def __init__(self) -> None:
        self._items: dict[str, Incident] = {}

    def create(self, incident: Incident) -> Incident:
        self._items[incident.incident_id] = incident
        return incident

    def get_by_id(self, incident_id: str) -> Incident | None:
        return self._items.get(incident_id)

    def find_active(
        self,
        machine_id: str,
        anomaly_type: AnomalyType,
    ) -> Incident | None:
        for incident in self._items.values():
            if (
                incident.machine_id == machine_id
                and incident.anomaly_type == anomaly_type
                and incident.is_active
            ):
                return incident
        return None

    def update_occurrence(
        self,
        incident_id: str,
        *,
        temperature_c: float,
        vibration_mm_s: float,
        severity: Severity,
        seen_at: datetime,
    ) -> Incident | None:
        current = self._items.get(incident_id)
        if current is None:
            return None
        updated = current.model_copy(
            update={
                "occurrence_count": current.occurrence_count + 1,
                "latest_temperature_c": temperature_c,
                "latest_vibration_mm_s": vibration_mm_s,
                "severity": severity,
                "last_seen_at": seen_at,
            }
        )
        self._items[incident_id] = updated
        return updated

    def update_status(
        self,
        incident_id: str,
        status: IncidentStatus,
    ) -> Incident | None:
        current = self._items.get(incident_id)
        if current is None:
            return None
        updated = current.model_copy(update={"status": status})
        self._items[incident_id] = updated
        return updated

    def record_approval(
        self,
        incident_id: str,
        approval: HumanApprovalDecision,
        new_status: IncidentStatus,
    ) -> Incident | None:
        current = self._items.get(incident_id)
        if current is None:
            return None
        updated = current.model_copy(
            update={"approval": approval, "status": new_status}
        )
        self._items[incident_id] = updated
        return updated

    def list_incidents(
        self,
        *,
        status: IncidentStatus | None = None,
        machine_id: str | None = None,
        limit: int = 50,
    ) -> list[Incident]:
        filtered = [
            inc
            for inc in self._items.values()
            if (status is None or inc.status == status)
            and (machine_id is None or inc.machine_id == machine_id)
        ]
        filtered.sort(key=lambda inc: inc.last_seen_at, reverse=True)
        return filtered[:limit]


class _MemoryWorkflowEventRepository:
    def __init__(self) -> None:
        self._items: list[WorkflowEvent] = []

    def append(self, event: WorkflowEvent) -> WorkflowEvent:
        self._items.append(event)
        return event

    def list_events(
        self,
        *,
        machine_id: str | None = None,
        incident_id: str | None = None,
        limit: int = 100,
    ) -> list[WorkflowEvent]:
        filtered = [
            ev
            for ev in self._items
            if (machine_id is None or ev.machine_id == machine_id)
            and (incident_id is None or ev.incident_id == incident_id)
        ]
        filtered.sort(key=lambda ev: ev.timestamp, reverse=True)
        return filtered[:limit]


@dataclass
class AppContainer:
    """Shared runtime dependencies stored on `app.state.container`."""

    settings: Settings
    reading_repo: Any
    incident_repo: Any
    event_repo: Any
    orchestrator: WorkflowOrchestrator
    simulator: SensorSimulator
    ws_manager: ConnectionManager
    storage_mode: str
    mongo_client: MongoClient | None = None


def build_container(
    settings: Settings | None = None,
    *,
    llm_client: ChatModelProvider | None = None,
    force_in_memory: bool = False,
) -> AppContainer:
    """Wire repositories, agents, orchestrator, simulator, and WebSocket manager."""
    cfg = settings or get_settings()
    mongo_client: MongoClient | None = None
    storage_mode = "in_memory"

    if not force_in_memory:
        try:
            client = create_mongo_client(cfg)
            if ping_database(client):
                db = get_database(client, cfg)
                ensure_indexes(db)
                reading_repo: Any = ReadingRepository(db)
                incident_repo: Any = IncidentRepository(db)
                event_repo: Any = WorkflowEventRepository(db)
                mongo_client = client
                storage_mode = "mongodb"
            else:
                client.close()
                logger.warning(
                    "MongoDB unreachable at startup; falling back to in-memory stores."
                )
        except Exception as exc:
            logger.warning(
                "MongoDB initialization failed (%s); falling back to in-memory stores.",
                exc,
            )

    if storage_mode == "in_memory":
        reading_repo = _MemoryReadingRepository()
        incident_repo = _MemoryIncidentRepository()
        event_repo = _MemoryWorkflowEventRepository()

    provider = llm_client or NemotronClient(cfg)
    orchestrator = WorkflowOrchestrator(
        monitoring_agent=MonitoringAgent(),
        predictive_agent=PredictiveAgent(provider),
        decision_agent=DecisionAgent(),
        execution_agent=ExecutionAgent(),
        deduplicator=IncidentDeduplicator(incident_repo),
        reading_repo=reading_repo,
        incident_repo=incident_repo,
        event_repo=event_repo,
    )

    return AppContainer(
        settings=cfg,
        reading_repo=reading_repo,
        incident_repo=incident_repo,
        event_repo=event_repo,
        orchestrator=orchestrator,
        simulator=SensorSimulator(),
        ws_manager=ConnectionManager(),
        storage_mode=storage_mode,
        mongo_client=mongo_client,
    )


async def _simulation_loop(container: AppContainer, interval_seconds: float) -> None:
    """Emit periodic normal sensor readings and broadcast them over WebSocket."""
    logger.info("Background simulator loop started (interval=%.1fs)", interval_seconds)
    while True:
        try:
            for reading in container.simulator.generate_batch():
                container.orchestrator.process_reading(reading)
                await container.ws_manager.broadcast_reading(reading)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("Simulator tick failed: %s", exc)
        await asyncio.sleep(interval_seconds)


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def create_app(
    container: AppContainer | None = None,
    *,
    enable_simulator: bool | None = None,
    simulator_interval_seconds: float | None = None,
) -> FastAPI:
    """Create and configure the FastAPI application."""
    settings = container.settings if container is not None else get_settings()
    configure_logging(settings.log_level)

    sim_enabled = (
        enable_simulator
        if enable_simulator is not None
        else _env_bool("ENABLE_SIMULATOR", True)
    )
    sim_interval = (
        simulator_interval_seconds
        if simulator_interval_seconds is not None
        else float(os.getenv("SIMULATOR_INTERVAL_SECONDS", "3.0"))
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app_container = container or build_container(settings)
        app.state.container = app_container
        app.state.simulator_enabled = sim_enabled

        sim_task: asyncio.Task[None] | None = None
        if sim_enabled:
            sim_task = asyncio.create_task(
                _simulation_loop(app_container, sim_interval)
            )

        logger.info(
            "%s started (storage=%s, simulator=%s)",
            settings.app_name,
            app_container.storage_mode,
            sim_enabled,
        )
        try:
            yield
        finally:
            if sim_task is not None:
                sim_task.cancel()
                with suppress(asyncio.CancelledError):
                    await sim_task
            if app_container.mongo_client is not None:
                app_container.mongo_client.close()
            logger.info("%s stopped cleanly", settings.app_name)

    app = FastAPI(title=settings.app_name, lifespan=lifespan)

    # Allow configured frontend origins (local Vite dev + deployed Vercel URL).
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.get_cors_origins(),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(api_router)
    app.include_router(ws_router)

    @app.get("/", tags=["health"])
    def root_status() -> dict[str, str]:
        return {"status": "ok", "app": settings.app_name}

    @app.get("/health", tags=["health"])
    def health_check() -> dict[str, Any]:
        active_container: AppContainer = app.state.container
        return {
            "status": "ok",
            "app": active_container.settings.app_name,
            "storage_mode": active_container.storage_mode,
            "ws_connections": active_container.ws_manager.connection_count,
            "simulator_enabled": app.state.simulator_enabled,
        }

    return app


app = create_app()
