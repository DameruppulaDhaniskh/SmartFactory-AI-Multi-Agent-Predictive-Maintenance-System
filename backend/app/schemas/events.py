"""Workflow event history schema for audit logging and UI timelines."""

from datetime import datetime, timezone
from enum import Enum
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field


class AgentName(str, Enum):
    """Actor responsible for emitting a workflow event."""

    MONITORING = "monitoring_agent"
    PREDICTIVE = "predictive_agent"
    DECISION = "decision_agent"
    EXECUTION = "execution_agent"
    ORCHESTRATOR = "orchestrator"
    HUMAN = "human_operator"


class EventType(str, Enum):
    """Lifecycle event types recorded across the workflow."""

    READING_RECEIVED = "READING_RECEIVED"
    NORMAL_CLEARED = "NORMAL_CLEARED"
    ANOMALY_DETECTED = "ANOMALY_DETECTED"
    DUPLICATE_SUPPRESSED = "DUPLICATE_SUPPRESSED"
    PREDICTION_GENERATED = "PREDICTION_GENERATED"
    LLM_FALLBACK_USED = "LLM_FALLBACK_USED"
    DECISION_PROPOSED = "DECISION_PROPOSED"
    APPROVAL_REQUIRED = "APPROVAL_REQUIRED"
    HUMAN_APPROVED = "HUMAN_APPROVED"
    HUMAN_REJECTED = "HUMAN_REJECTED"
    ACTION_EXECUTED = "ACTION_EXECUTED"
    ACTION_BLOCKED = "ACTION_BLOCKED"
    WORKFLOW_FAILED = "WORKFLOW_FAILED"


class WorkflowEvent(BaseModel):
    """Append-only event tracking every agent and operator action.

    Note: `payload` stores a JSON-serialized snapshot strictly at the
    persistence/WebSocket boundary. Agents never pass raw dicts to each other.
    """

    model_config = ConfigDict(extra="forbid")

    event_id: str = Field(default_factory=lambda: str(uuid4()))
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    machine_id: str = Field(min_length=1)
    incident_id: str | None = None
    agent_name: AgentName
    event_type: EventType
    payload: dict[str, Any] = Field(default_factory=dict)

    @classmethod
    def from_model(
        cls,
        *,
        machine_id: str,
        agent_name: AgentName,
        event_type: EventType,
        model: BaseModel | None = None,
        incident_id: str | None = None,
    ) -> "WorkflowEvent":
        """Build a WorkflowEvent by serializing a validated Pydantic model."""
        payload = model.model_dump(mode="json") if model is not None else {}
        return cls(
            machine_id=machine_id,
            incident_id=incident_id,
            agent_name=agent_name,
            event_type=event_type,
            payload=payload,
        )
