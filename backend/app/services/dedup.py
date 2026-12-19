"""Lightweight active-incident deduplication service.

Matches incoming anomalies by (machine_id, anomaly_type) against active
incidents so ongoing faults increment an existing record instead of spawning
duplicate incidents or triggering redundant Nemotron API calls.
"""

from datetime import datetime
from typing import Protocol

from pydantic import BaseModel, ConfigDict
from pymongo.errors import DuplicateKeyError

from app.schemas.agents import AnomalyAlert
from app.schemas.incidents import AnomalyType, Incident, IncidentStatus, Severity


class IncidentStore(Protocol):
    """Minimal repository contract needed by IncidentDeduplicator."""

    def find_active(
        self,
        machine_id: str,
        anomaly_type: AnomalyType,
    ) -> Incident | None: ...

    def create(self, incident: Incident) -> Incident: ...

    def update_occurrence(
        self,
        incident_id: str,
        *,
        temperature_c: float,
        vibration_mm_s: float,
        severity: Severity,
        seen_at: datetime,
    ) -> Incident | None: ...


class DedupResult(BaseModel):
    """Structured outcome returned to the orchestrator after dedup check."""

    model_config = ConfigDict(extra="forbid")

    is_duplicate: bool
    incident: Incident
    should_analyze: bool


def _higher_severity(current: Severity, incoming: Severity) -> Severity:
    """Never downgrade an active CRITICAL incident back to WARNING."""
    if current == Severity.CRITICAL or incoming == Severity.CRITICAL:
        return Severity.CRITICAL
    return Severity.WARNING


class IncidentDeduplicator:
    """Prevents duplicate active incidents for the same ongoing anomaly."""

    def __init__(self, incident_repo: IncidentStore) -> None:
        self._repo = incident_repo

    def process_alert(self, alert: AnomalyAlert) -> DedupResult:
        """Update an active matching incident or create a new one."""
        existing = self._repo.find_active(alert.machine_id, alert.anomaly_type)
        if existing is not None:
            return self._record_duplicate(existing, alert)

        new_incident = Incident(
            machine_id=alert.machine_id,
            anomaly_type=alert.anomaly_type,
            severity=alert.severity,
            status=IncidentStatus.DETECTED,
            occurrence_count=1,
            first_seen_at=alert.detected_at,
            last_seen_at=alert.detected_at,
            latest_temperature_c=alert.observed_temperature_c,
            latest_vibration_mm_s=alert.observed_vibration_mm_s,
        )

        try:
            created = self._repo.create(new_incident)
        except DuplicateKeyError:
            # Guard against concurrent inserts hitting the partial unique index.
            existing = self._repo.find_active(alert.machine_id, alert.anomaly_type)
            if existing is None:
                raise
            return self._record_duplicate(existing, alert)

        return DedupResult(
            is_duplicate=False,
            incident=created,
            should_analyze=True,
        )

    def _record_duplicate(
        self,
        existing: Incident,
        alert: AnomalyAlert,
    ) -> DedupResult:
        severity = _higher_severity(existing.severity, alert.severity)
        seen_at = max(existing.last_seen_at, alert.detected_at)
        updated = self._repo.update_occurrence(
            existing.incident_id,
            temperature_c=alert.observed_temperature_c,
            vibration_mm_s=alert.observed_vibration_mm_s,
            severity=severity,
            seen_at=seen_at,
        )
        # If the record vanished between lookup and update, fall back cleanly.
        incident = updated or existing
        return DedupResult(
            is_duplicate=True,
            incident=incident,
            should_analyze=False,
        )
