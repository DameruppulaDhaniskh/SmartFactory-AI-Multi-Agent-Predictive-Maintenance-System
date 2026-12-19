"""CRUD repositories for sensor readings, incidents, and workflow events."""

from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel
from pymongo import DESCENDING, ReturnDocument
from pymongo.database import Database

from app.db.mongo import EVENTS_COLLECTION, INCIDENTS_COLLECTION, READINGS_COLLECTION
from app.schemas.events import WorkflowEvent
from app.schemas.incidents import (
    ACTIVE_INCIDENT_STATUSES,
    AnomalyType,
    HumanApprovalDecision,
    Incident,
    IncidentStatus,
    Severity,
)
from app.schemas.telemetry import SensorReading


def _normalize_value(value: Any) -> Any:
    """Convert Enum members to plain strings while preserving BSON datetimes."""
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, dict):
        return {k: _normalize_value(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_normalize_value(item) for item in value]
    return value


def _to_document(model: BaseModel) -> dict[str, Any]:
    """Serialize a Pydantic model for MongoDB insertion."""
    return _normalize_value(model.model_dump(mode="python"))


def _strip_mongo_id(doc: dict[str, Any]) -> dict[str, Any]:
    """Remove MongoDB's internal _id field before strict Pydantic validation."""
    return {key: value for key, value in doc.items() if key != "_id"}


class ReadingRepository:
    """Persistence helpers for simulated machine sensor readings."""

    def __init__(self, db: Database) -> None:
        self._collection = db[READINGS_COLLECTION]

    def save(self, reading: SensorReading) -> SensorReading:
        self._collection.insert_one(_to_document(reading))
        return reading

    def list_recent(
        self,
        *,
        machine_id: str | None = None,
        limit: int = 50,
    ) -> list[SensorReading]:
        query: dict[str, Any] = {}
        if machine_id is not None:
            query["machine_id"] = machine_id
        cursor = self._collection.find(query).sort("timestamp", DESCENDING).limit(limit)
        return [SensorReading.model_validate(_strip_mongo_id(doc)) for doc in cursor]


class IncidentRepository:
    """Persistence helpers for incidents and active-incident deduplication."""

    def __init__(self, db: Database) -> None:
        self._collection = db[INCIDENTS_COLLECTION]

    def create(self, incident: Incident) -> Incident:
        self._collection.insert_one(_to_document(incident))
        return incident

    def get_by_id(self, incident_id: str) -> Incident | None:
        doc = self._collection.find_one({"incident_id": incident_id})
        if doc is None:
            return None
        return Incident.model_validate(_strip_mongo_id(doc))

    def find_active(
        self,
        machine_id: str,
        anomaly_type: AnomalyType,
    ) -> Incident | None:
        active_values = [status.value for status in ACTIVE_INCIDENT_STATUSES]
        doc = self._collection.find_one(
            {
                "machine_id": machine_id,
                "anomaly_type": anomaly_type.value,
                "status": {"$in": active_values},
            }
        )
        if doc is None:
            return None
        return Incident.model_validate(_strip_mongo_id(doc))

    def update_occurrence(
        self,
        incident_id: str,
        *,
        temperature_c: float,
        vibration_mm_s: float,
        severity: Severity,
        seen_at: datetime,
    ) -> Incident | None:
        doc = self._collection.find_one_and_update(
            {"incident_id": incident_id},
            {
                "$inc": {"occurrence_count": 1},
                "$set": {
                    "latest_temperature_c": temperature_c,
                    "latest_vibration_mm_s": vibration_mm_s,
                    "severity": severity.value,
                    "last_seen_at": seen_at,
                },
            },
            return_document=ReturnDocument.AFTER,
        )
        if doc is None:
            return None
        return Incident.model_validate(_strip_mongo_id(doc))

    def update_status(
        self,
        incident_id: str,
        status: IncidentStatus,
    ) -> Incident | None:
        doc = self._collection.find_one_and_update(
            {"incident_id": incident_id},
            {"$set": {"status": status.value}},
            return_document=ReturnDocument.AFTER,
        )
        if doc is None:
            return None
        return Incident.model_validate(_strip_mongo_id(doc))

    def record_approval(
        self,
        incident_id: str,
        approval: HumanApprovalDecision,
        new_status: IncidentStatus,
    ) -> Incident | None:
        doc = self._collection.find_one_and_update(
            {"incident_id": incident_id},
            {
                "$set": {
                    "approval": _to_document(approval),
                    "status": new_status.value,
                }
            },
            return_document=ReturnDocument.AFTER,
        )
        if doc is None:
            return None
        return Incident.model_validate(_strip_mongo_id(doc))

    def list_incidents(
        self,
        *,
        status: IncidentStatus | None = None,
        machine_id: str | None = None,
        limit: int = 50,
    ) -> list[Incident]:
        query: dict[str, Any] = {}
        if status is not None:
            query["status"] = status.value
        if machine_id is not None:
            query["machine_id"] = machine_id
        cursor = (
            self._collection.find(query).sort("last_seen_at", DESCENDING).limit(limit)
        )
        return [Incident.model_validate(_strip_mongo_id(doc)) for doc in cursor]


class WorkflowEventRepository:
    """Append-only persistence helpers for agent workflow event history."""

    def __init__(self, db: Database) -> None:
        self._collection = db[EVENTS_COLLECTION]

    def append(self, event: WorkflowEvent) -> WorkflowEvent:
        self._collection.insert_one(_to_document(event))
        return event

    def list_events(
        self,
        *,
        machine_id: str | None = None,
        incident_id: str | None = None,
        limit: int = 100,
    ) -> list[WorkflowEvent]:
        query: dict[str, Any] = {}
        if machine_id is not None:
            query["machine_id"] = machine_id
        if incident_id is not None:
            query["incident_id"] = incident_id
        cursor = self._collection.find(query).sort("timestamp", DESCENDING).limit(limit)
        return [WorkflowEvent.model_validate(_strip_mongo_id(doc)) for doc in cursor]
