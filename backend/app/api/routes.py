"""REST API endpoints for SmartFactory AI."""

from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field

from app.core.machine_config import get_all_machine_thresholds, get_machine_thresholds
from app.orchestrator.workflow import WorkflowOutcome
from app.schemas.events import WorkflowEvent
from app.schemas.incidents import (
    HumanApprovalDecision,
    Incident,
    IncidentStatus,
    Severity,
)
from app.schemas.telemetry import MachineThresholds, SensorReading
from app.simulation.simulator import FaultMode

router = APIRouter(prefix="/api", tags=["smartfactory"])


class ApproveIncidentRequest(BaseModel):
    """Payload submitted by a human operator to approve or reject an action."""

    model_config = ConfigDict(extra="forbid")

    approved: bool
    notes: str = ""
    decided_by: str = Field(default="operator", min_length=1)


class SimulateFaultRequest(BaseModel):
    """Payload to inject a synthetic sensor fault for live workflow demos."""

    model_config = ConfigDict(extra="forbid")

    machine_id: str = Field(min_length=1)
    fault: FaultMode = FaultMode.OVERHEAT
    severity: Severity = Severity.CRITICAL


def _get_container(request: Request) -> Any:
    return request.app.state.container


async def _broadcast_new_events(
    container: Any,
    *,
    machine_id: str | None,
    previous_event_ids: set[str],
) -> None:
    """Broadcast newly persisted WorkflowEvent entries in chronological order."""
    recent = container.event_repo.list_events(machine_id=machine_id, limit=50)
    new_events = [ev for ev in reversed(recent) if ev.event_id not in previous_event_ids]
    for event in new_events:
        await container.ws_manager.broadcast_event(event)


@router.get("/machines", response_model=list[MachineThresholds])
def list_machines() -> list[MachineThresholds]:
    """List all configured machines and their temperature/vibration thresholds."""
    return list(get_all_machine_thresholds().values())


@router.get("/readings", response_model=list[SensorReading])
def list_readings(
    request: Request,
    machine_id: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=500),
) -> list[SensorReading]:
    """Return recent simulated sensor readings, optionally filtered by machine."""
    container = _get_container(request)
    return container.reading_repo.list_recent(machine_id=machine_id, limit=limit)


@router.get("/incidents", response_model=list[Incident])
def list_incidents(
    request: Request,
    incident_status: IncidentStatus | None = Query(default=None, alias="status"),
    machine_id: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=500),
) -> list[Incident]:
    """Return active and historical incidents, optionally filtered."""
    container = _get_container(request)
    return container.incident_repo.list_incidents(
        status=incident_status,
        machine_id=machine_id,
        limit=limit,
    )


@router.get("/events", response_model=list[WorkflowEvent])
def list_events(
    request: Request,
    machine_id: str | None = Query(default=None),
    incident_id: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
) -> list[WorkflowEvent]:
    """Return workflow event history for agent traceability and UI timelines."""
    container = _get_container(request)
    return container.event_repo.list_events(
        machine_id=machine_id,
        incident_id=incident_id,
        limit=limit,
    )


@router.post("/incidents/{incident_id}/approve", response_model=WorkflowOutcome)
async def approve_incident(
    incident_id: str,
    body: ApproveIncidentRequest,
    request: Request,
) -> WorkflowOutcome:
    """Submit an explicit human decision to execute or reject a critical action."""
    container = _get_container(request)
    existing = container.incident_repo.get_by_id(incident_id)
    if existing is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Incident '{incident_id}' not found.",
        )

    previous_ids = {
        ev.event_id
        for ev in container.event_repo.list_events(
            machine_id=existing.machine_id, limit=50
        )
    }

    decision = HumanApprovalDecision(
        incident_id=incident_id,
        approved=body.approved,
        decided_by=body.decided_by,
        comment=body.notes,
    )

    try:
        outcome = container.orchestrator.submit_approval(decision)
    except KeyError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(exc)
        ) from exc

    if outcome.incident is not None:
        await container.ws_manager.broadcast_incident(outcome.incident)
    await _broadcast_new_events(
        container,
        machine_id=existing.machine_id,
        previous_event_ids=previous_ids,
    )
    return outcome


@router.post("/simulate/fault", response_model=WorkflowOutcome)
async def simulate_fault(
    body: SimulateFaultRequest,
    request: Request,
) -> WorkflowOutcome:
    """Generate a synthetic sensor reading/fault and run it through the workflow."""
    try:
        get_machine_thresholds(body.machine_id)
    except KeyError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc

    container = _get_container(request)
    previous_ids = {
        ev.event_id
        for ev in container.event_repo.list_events(
            machine_id=body.machine_id, limit=50
        )
    }

    reading = container.simulator.generate_reading(
        body.machine_id,
        fault=body.fault,
        severity=body.severity,
    )
    outcome = container.orchestrator.process_reading(reading)

    await container.ws_manager.broadcast_reading(reading)
    if outcome.incident is not None:
        await container.ws_manager.broadcast_incident(outcome.incident)
    await _broadcast_new_events(
        container,
        machine_id=body.machine_id,
        previous_event_ids=previous_ids,
    )
    return outcome
