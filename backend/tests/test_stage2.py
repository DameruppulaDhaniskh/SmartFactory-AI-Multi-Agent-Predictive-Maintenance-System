"""Stage 2 tests for simulator, safety rules, deduplication, and DB layer.

Uses lightweight in-memory fakes so all tests run without a live MongoDB server.
"""

import random
from datetime import datetime, timedelta, timezone
from typing import Any

import pytest
from pymongo.errors import DuplicateKeyError

from app.core.machine_config import get_machine_thresholds, list_machine_ids
from app.db.mongo import (
    EVENTS_COLLECTION,
    INCIDENTS_COLLECTION,
    READINGS_COLLECTION,
    ensure_indexes,
)
from app.db.repositories import (
    IncidentRepository,
    ReadingRepository,
    WorkflowEventRepository,
    _to_document,
)
from app.rules.safety_rules import (
    build_fallback_prediction,
    classify_risk,
    evaluate_reading,
    is_safety_critical,
)
from app.schemas.agents import PredictionSource
from app.schemas.events import AgentName, EventType, WorkflowEvent
from app.schemas.incidents import (
    ACTIVE_INCIDENT_STATUSES,
    AnomalyType,
    HumanApprovalDecision,
    Incident,
    IncidentStatus,
    RiskLevel,
    Severity,
)
from app.schemas.telemetry import MachineStatus, SensorReading
from app.services.dedup import IncidentDeduplicator
from app.simulation.simulator import FaultMode, SensorSimulator


class InMemoryIncidentRepo:
    """Simple in-memory fake implementing IncidentStore for dedup tests."""

    def __init__(self, *, fail_next_create_as_duplicate: bool = False) -> None:
        self.items: dict[str, Incident] = {}
        self.fail_next_create_as_duplicate = fail_next_create_as_duplicate

    def find_active(
        self,
        machine_id: str,
        anomaly_type: AnomalyType,
    ) -> Incident | None:
        for incident in self.items.values():
            if (
                incident.machine_id == machine_id
                and incident.anomaly_type == anomaly_type
                and incident.is_active
            ):
                return incident
        return None

    def create(self, incident: Incident) -> Incident:
        if self.fail_next_create_as_duplicate:
            self.fail_next_create_as_duplicate = False
            raise DuplicateKeyError("Simulated partial unique index conflict")
        self.items[incident.incident_id] = incident
        return incident

    def update_occurrence(
        self,
        incident_id: str,
        *,
        temperature_c: float,
        vibration_mm_s: float,
        severity: Severity,
        seen_at: datetime,
    ) -> Incident | None:
        current = self.items.get(incident_id)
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
        self.items[incident_id] = updated
        return updated


class FakeCursor(list[dict[str, Any]]):
    """Minimal cursor supporting .sort().limit() for repository tests."""

    def sort(self, key: str, direction: int) -> "FakeCursor":
        reverse = direction < 0
        self[:] = sorted(self, key=lambda doc: doc[key], reverse=reverse)
        return self

    def limit(self, count: int) -> "FakeCursor":
        return FakeCursor(self[:count])


class FakeCollection:
    """In-memory stand-in for a PyMongo Collection."""

    def __init__(self) -> None:
        self.docs: list[dict[str, Any]] = []
        self.indexes: list[dict[str, Any]] = []

    def create_index(self, keys: list[tuple[str, int]], **kwargs: Any) -> str:
        name = kwargs.get("name", "unnamed")
        self.indexes.append({"keys": keys, "kwargs": kwargs})
        return name

    def insert_one(self, document: dict[str, Any]) -> None:
        stored = dict(document)
        stored["_id"] = f"fake-{len(self.docs) + 1}"
        self.docs.append(stored)

    def find_one(self, query: dict[str, Any]) -> dict[str, Any] | None:
        for doc in self.docs:
            if self._matches(doc, query):
                return dict(doc)
        return None

    def find(self, query: dict[str, Any]) -> FakeCursor:
        return FakeCursor(dict(doc) for doc in self.docs if self._matches(doc, query))

    def find_one_and_update(
        self,
        query: dict[str, Any],
        update: dict[str, Any],
        *,
        return_document: Any = None,
    ) -> dict[str, Any] | None:
        for doc in self.docs:
            if not self._matches(doc, query):
                continue
            for field, amount in update.get("$inc", {}).items():
                doc[field] = doc.get(field, 0) + amount
            for field, value in update.get("$set", {}).items():
                doc[field] = value
            return dict(doc)
        return None

    @staticmethod
    def _matches(doc: dict[str, Any], query: dict[str, Any]) -> bool:
        for key, expected in query.items():
            actual = doc.get(key)
            if isinstance(expected, dict) and "$in" in expected:
                if actual not in expected["$in"]:
                    return False
            elif actual != expected:
                return False
        return True


class FakeDatabase:
    """In-memory stand-in for a PyMongo Database."""

    def __init__(self, name: str = "smartfactory_test") -> None:
        self.name = name
        self._collections: dict[str, FakeCollection] = {}

    def __getitem__(self, name: str) -> FakeCollection:
        return self._collections.setdefault(name, FakeCollection())


# --- Simulator tests ---


def test_simulator_normal_readings_stay_within_thresholds() -> None:
    sim = SensorSimulator(rng=random.Random(42))
    for machine_id in list_machine_ids():
        thresholds = get_machine_thresholds(machine_id)
        for _ in range(20):
            reading = sim.generate_reading(machine_id, fault=FaultMode.NONE)
            assert reading.status == MachineStatus.NORMAL
            assert reading.temperature_c < thresholds.temp_warning_c
            assert reading.vibration_mm_s < thresholds.vibration_warning_mm_s
            assert evaluate_reading(reading) is None


def test_simulator_fault_injection_matches_safety_rules() -> None:
    sim = SensorSimulator(rng=random.Random(7))

    overheat_warn = sim.generate_reading(
        "CNC-01", fault=FaultMode.OVERHEAT, severity=Severity.WARNING
    )
    alert = evaluate_reading(overheat_warn)
    assert alert is not None
    assert alert.anomaly_type == AnomalyType.OVERHEAT
    assert alert.severity == Severity.WARNING

    vib_crit = sim.generate_reading(
        "CONV-01", fault=FaultMode.HIGH_VIBRATION, severity=Severity.CRITICAL
    )
    alert = evaluate_reading(vib_crit)
    assert alert is not None
    assert alert.anomaly_type == AnomalyType.HIGH_VIBRATION
    assert alert.severity == Severity.CRITICAL

    combined_crit = sim.generate_reading(
        "PRESS-01", fault=FaultMode.COMBINED, severity=Severity.CRITICAL
    )
    alert = evaluate_reading(combined_crit)
    assert alert is not None
    assert alert.anomaly_type == AnomalyType.COMBINED
    assert alert.severity == Severity.CRITICAL


def test_simulator_generate_batch_injects_targeted_fault() -> None:
    sim = SensorSimulator(rng=random.Random(99))
    batch = sim.generate_batch(
        fault_map={"OVEN-01": (FaultMode.OVERHEAT, Severity.CRITICAL)}
    )
    assert len(batch) == len(list_machine_ids())
    by_id = {reading.machine_id: reading for reading in batch}
    assert by_id["OVEN-01"].status == MachineStatus.CRITICAL
    assert by_id["CNC-01"].status == MachineStatus.NORMAL


# --- Safety rules tests ---


def test_safety_rules_boundary_and_combined_warning_is_critical() -> None:
    thresholds = get_machine_thresholds("CNC-01")

    # Exact warning boundary on both metrics triggers COMBINED and escalates risk.
    reading = SensorReading(
        machine_id="CNC-01",
        temperature_c=thresholds.temp_warning_c,
        vibration_mm_s=thresholds.vibration_warning_mm_s,
    )
    alert = evaluate_reading(reading)
    assert alert is not None
    assert alert.anomaly_type == AnomalyType.COMBINED
    assert alert.severity == Severity.WARNING

    risk_level, is_critical, requires_approval, reason = classify_risk(alert)
    assert risk_level == RiskLevel.CRITICAL
    assert is_critical is True
    assert requires_approval is True
    assert is_safety_critical(alert) is True
    assert "safety-critical" in reason.lower()


def test_safety_rules_single_warning_does_not_require_approval() -> None:
    thresholds = get_machine_thresholds("CONV-01")
    reading = SensorReading(
        machine_id="CONV-01",
        temperature_c=thresholds.temp_warning_c + 2.0,
        vibration_mm_s=1.0,
    )
    alert = evaluate_reading(reading)
    assert alert is not None
    risk_level, is_critical, requires_approval, _ = classify_risk(alert)
    assert risk_level == RiskLevel.MEDIUM
    assert is_critical is False
    assert requires_approval is False


def test_fallback_prediction_is_deterministic_and_valid() -> None:
    sim = SensorSimulator(rng=random.Random(3))
    reading = sim.generate_reading(
        "OVEN-01", fault=FaultMode.OVERHEAT, severity=Severity.CRITICAL
    )
    alert = evaluate_reading(reading)
    assert alert is not None

    pred = build_fallback_prediction("inc-fallback-1", alert)
    assert pred.source == PredictionSource.DETERMINISTIC_FALLBACK
    assert 0.0 <= pred.failure_probability <= 1.0
    assert pred.urgency == Severity.CRITICAL


# --- Deduplication tests ---


def test_dedup_suppresses_duplicates_and_escalates_without_downgrade() -> None:
    repo = InMemoryIncidentRepo()
    dedup = IncidentDeduplicator(repo)
    base_time = datetime.now(timezone.utc)

    t = get_machine_thresholds("CNC-01")
    warn_alert = evaluate_reading(
        SensorReading(
            machine_id="CNC-01",
            timestamp=base_time,
            temperature_c=t.temp_warning_c + 2.0,
            vibration_mm_s=1.0,
        )
    )
    crit_alert = evaluate_reading(
        SensorReading(
            machine_id="CNC-01",
            timestamp=base_time + timedelta(seconds=5),
            temperature_c=t.temp_critical_c + 4.0,
            vibration_mm_s=1.2,
        )
    )
    later_warn = evaluate_reading(
        SensorReading(
            machine_id="CNC-01",
            timestamp=base_time + timedelta(seconds=10),
            temperature_c=t.temp_warning_c + 3.0,
            vibration_mm_s=1.1,
        )
    )
    assert warn_alert and crit_alert and later_warn

    first = dedup.process_alert(warn_alert)
    assert first.is_duplicate is False
    assert first.should_analyze is True
    assert first.incident.occurrence_count == 1

    second = dedup.process_alert(crit_alert)
    assert second.is_duplicate is True
    assert second.should_analyze is False
    assert second.incident.incident_id == first.incident.incident_id
    assert second.incident.occurrence_count == 2
    assert second.incident.severity == Severity.CRITICAL

    third = dedup.process_alert(later_warn)
    assert third.is_duplicate is True
    assert third.incident.occurrence_count == 3
    # Never downgrade CRITICAL back to WARNING.
    assert third.incident.severity == Severity.CRITICAL


def test_dedup_allows_new_incident_after_resolution_or_different_key() -> None:
    repo = InMemoryIncidentRepo()
    dedup = IncidentDeduplicator(repo)
    sim = SensorSimulator(rng=random.Random(11))

    alert_cnc_temp = evaluate_reading(
        sim.generate_reading("CNC-01", fault=FaultMode.OVERHEAT)
    )
    alert_cnc_vib = evaluate_reading(
        sim.generate_reading("CNC-01", fault=FaultMode.HIGH_VIBRATION)
    )
    assert alert_cnc_temp and alert_cnc_vib

    first = dedup.process_alert(alert_cnc_temp)
    other_type = dedup.process_alert(alert_cnc_vib)
    assert first.incident.incident_id != other_type.incident.incident_id
    assert other_type.is_duplicate is False

    # Mark first incident resolved; recurrence should create a new incident.
    repo.items[first.incident.incident_id] = first.incident.model_copy(
        update={"status": IncidentStatus.RESOLVED}
    )
    recurrence = dedup.process_alert(alert_cnc_temp)
    assert recurrence.is_duplicate is False
    assert recurrence.should_analyze is True
    assert recurrence.incident.incident_id != first.incident.incident_id


def test_dedup_handles_duplicate_key_race_cleanly() -> None:
    sim = SensorSimulator(rng=random.Random(5))
    alert = evaluate_reading(sim.generate_reading("PRESS-01", fault=FaultMode.OVERHEAT))
    assert alert is not None

    existing = Incident(
        machine_id=alert.machine_id,
        anomaly_type=alert.anomaly_type,
        severity=alert.severity,
        status=IncidentStatus.DETECTED,
        first_seen_at=alert.detected_at,
        last_seen_at=alert.detected_at,
        latest_temperature_c=alert.observed_temperature_c,
        latest_vibration_mm_s=alert.observed_vibration_mm_s,
    )

    class RacingRepo(InMemoryIncidentRepo):
        def __init__(self) -> None:
            super().__init__(fail_next_create_as_duplicate=True)
            self._lookup_count = 0

        def find_active(
            self,
            machine_id: str,
            anomaly_type: AnomalyType,
        ) -> Incident | None:
            self._lookup_count += 1
            if self._lookup_count == 1:
                return None
            return super().find_active(machine_id, anomaly_type)

        def create(self, incident: Incident) -> Incident:
            if self.fail_next_create_as_duplicate:
                self.fail_next_create_as_duplicate = False
                self.items[existing.incident_id] = existing
                raise DuplicateKeyError("Simulated concurrent insert")
            return super().create(incident)

    dedup = IncidentDeduplicator(RacingRepo())
    result = dedup.process_alert(alert)
    assert result.is_duplicate is True
    assert result.should_analyze is False
    assert result.incident.incident_id == existing.incident_id
    assert result.incident.occurrence_count == 2


# --- Mongo index & repository tests ---


def test_ensure_indexes_creates_active_dedup_partial_unique_index() -> None:
    db = FakeDatabase()
    ensure_indexes(db)  # type: ignore[arg-type]

    incident_indexes = {
        idx["kwargs"]["name"]: idx for idx in db[INCIDENTS_COLLECTION].indexes
    }
    assert "idx_incidents_active_dedup" in incident_indexes
    dedup_idx = incident_indexes["idx_incidents_active_dedup"]
    assert dedup_idx["kwargs"]["unique"] is True
    expected_statuses = {s.value for s in ACTIVE_INCIDENT_STATUSES}
    actual_statuses = set(
        dedup_idx["kwargs"]["partialFilterExpression"]["status"]["$in"]
    )
    assert actual_statuses == expected_statuses
    assert len(db[READINGS_COLLECTION].indexes) == 1
    assert len(db[EVENTS_COLLECTION].indexes) == 3


def test_repositories_round_trip_with_enum_normalization_and_id_stripping() -> None:
    db = FakeDatabase()
    reading_repo = ReadingRepository(db)  # type: ignore[arg-type]
    incident_repo = IncidentRepository(db)  # type: ignore[arg-type]
    event_repo = WorkflowEventRepository(db)  # type: ignore[arg-type]

    sim = SensorSimulator(rng=random.Random(12))
    reading = sim.generate_reading("CNC-01", fault=FaultMode.OVERHEAT)
    raw_doc = _to_document(reading)
    assert isinstance(raw_doc["status"], str)
    assert isinstance(raw_doc["timestamp"], datetime)

    reading_repo.save(reading)
    recent = reading_repo.list_recent(machine_id="CNC-01", limit=5)
    assert len(recent) == 1
    assert recent[0].machine_id == "CNC-01"

    alert = evaluate_reading(reading)
    assert alert is not None
    incident = Incident(
        incident_id="inc-repo-1",
        machine_id=alert.machine_id,
        anomaly_type=alert.anomaly_type,
        severity=alert.severity,
        first_seen_at=alert.detected_at,
        last_seen_at=alert.detected_at,
        latest_temperature_c=alert.observed_temperature_c,
        latest_vibration_mm_s=alert.observed_vibration_mm_s,
    )
    incident_repo.create(incident)
    found = incident_repo.find_active("CNC-01", AnomalyType.OVERHEAT)
    assert found is not None and found.incident_id == "inc-repo-1"

    approval = HumanApprovalDecision(
        incident_id="inc-repo-1",
        approved=True,
        decided_by="plant-manager",
        comment="Proceed with controlled stop",
    )
    updated = incident_repo.record_approval(
        "inc-repo-1", approval, IncidentStatus.EXECUTING
    )
    assert updated is not None
    assert updated.status == IncidentStatus.EXECUTING
    assert updated.approval is not None and updated.approval.approved is True

    event = WorkflowEvent.from_model(
        machine_id="CNC-01",
        incident_id="inc-repo-1",
        agent_name=AgentName.MONITORING,
        event_type=EventType.ANOMALY_DETECTED,
        model=alert,
    )
    event_repo.append(event)
    events = event_repo.list_events(incident_id="inc-repo-1")
    assert len(events) == 1
    assert events[0].event_type == EventType.ANOMALY_DETECTED
