"""Incident lifecycle, classification, and human approval schemas."""

from datetime import datetime, timezone
from enum import Enum
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, model_validator


class AnomalyType(str, Enum):
    """Category of anomaly detected by the Monitoring Agent."""

    OVERHEAT = "OVERHEAT"
    HIGH_VIBRATION = "HIGH_VIBRATION"
    COMBINED = "COMBINED"


class Severity(str, Enum):
    """Severity level for anomalies and predictions."""

    WARNING = "WARNING"
    CRITICAL = "CRITICAL"


class RiskLevel(str, Enum):
    """Risk classification assigned to a proposed maintenance action."""

    LOW = "LOW"
    MEDIUM = "MEDIUM"
    CRITICAL = "CRITICAL"


class IncidentStatus(str, Enum):
    """States owned by the central workflow orchestrator."""

    DETECTED = "DETECTED"
    ANALYZING = "ANALYZING"
    DECIDING = "DECIDING"
    PENDING_APPROVAL = "PENDING_APPROVAL"
    EXECUTING = "EXECUTING"
    RESOLVED = "RESOLVED"
    REJECTED = "REJECTED"
    FAILED = "FAILED"


# Used by lightweight deduplication: only one active incident per (machine_id, anomaly_type).
ACTIVE_INCIDENT_STATUSES: frozenset[IncidentStatus] = frozenset(
    {
        IncidentStatus.DETECTED,
        IncidentStatus.ANALYZING,
        IncidentStatus.DECIDING,
        IncidentStatus.PENDING_APPROVAL,
        IncidentStatus.EXECUTING,
    }
)


class HumanApprovalDecision(BaseModel):
    """Explicit human decision required before critical actions can execute."""

    model_config = ConfigDict(extra="forbid")

    incident_id: str = Field(min_length=1)
    approved: bool
    decided_by: str = Field(min_length=1)
    comment: str = ""
    decided_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class Incident(BaseModel):
    """Tracked industrial incident with deduplication metadata."""

    model_config = ConfigDict(extra="forbid")

    incident_id: str = Field(default_factory=lambda: str(uuid4()))
    machine_id: str = Field(min_length=1)
    anomaly_type: AnomalyType
    severity: Severity
    status: IncidentStatus = IncidentStatus.DETECTED
    occurrence_count: int = Field(default=1, ge=1)
    first_seen_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    last_seen_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    latest_temperature_c: float
    latest_vibration_mm_s: float = Field(ge=0.0)
    approval: HumanApprovalDecision | None = None

    @model_validator(mode="after")
    def validate_incident_invariants(self) -> "Incident":
        if self.last_seen_at < self.first_seen_at:
            raise ValueError("last_seen_at cannot be earlier than first_seen_at")
        if self.approval is not None and self.approval.incident_id != self.incident_id:
            raise ValueError("approval.incident_id must match incident.incident_id")
        return self

    @property
    def is_active(self) -> bool:
        """Return True while this incident blocks duplicate creation."""
        return self.status in ACTIVE_INCIDENT_STATUSES

    @property
    def dedup_key(self) -> tuple[str, AnomalyType]:
        """Logical key used to deduplicate ongoing anomalies."""
        return (self.machine_id, self.anomaly_type)
