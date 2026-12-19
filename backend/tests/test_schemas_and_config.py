"""Stage 1 tests verifying configuration, threshold lookups, and schemas."""

from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.core.logging import configure_logging, get_logger
from app.core.machine_config import (
    get_all_machine_thresholds,
    get_machine_thresholds,
    list_machine_ids,
)
from app.schemas.agents import (
    AnomalyAlert,
    DecisionProposal,
    ExecutionRequest,
    MonitoringResult,
    PredictionResult,
    PredictionSource,
)
from app.schemas.events import AgentName, EventType, WorkflowEvent
from app.schemas.incidents import (
    AnomalyType,
    HumanApprovalDecision,
    Incident,
    IncidentStatus,
    RiskLevel,
    Severity,
)
from app.schemas.telemetry import MachineStatus, MachineThresholds, SensorReading


def _make_sample_alert(machine_id: str = "CNC-01") -> AnomalyAlert:
    thresholds = get_machine_thresholds(machine_id)
    return AnomalyAlert(
        machine_id=machine_id,
        anomaly_type=AnomalyType.OVERHEAT,
        severity=Severity.CRITICAL,
        breached_metrics=["temperature_c"],
        observed_temperature_c=95.0,
        observed_vibration_mm_s=3.0,
        warning_threshold_temp_c=thresholds.temp_warning_c,
        critical_threshold_temp_c=thresholds.temp_critical_c,
        warning_threshold_vibration_mm_s=thresholds.vibration_warning_mm_s,
        critical_threshold_vibration_mm_s=thresholds.vibration_critical_mm_s,
    )


def test_settings_defaults_without_env_file() -> None:
    settings = Settings(_env_file=None)
    assert settings.app_name == "SmartFactory AI"
    assert settings.nvidia_api_key is None
    assert settings.nemotron_timeout_seconds > 0


def test_logging_configuration_is_idempotent() -> None:
    configure_logging("INFO")
    configure_logging("DEBUG")
    logger = get_logger("smartfactory.test")
    assert logger.name == "smartfactory.test"


def test_machine_threshold_lookups_and_copy_safety() -> None:
    ids = list_machine_ids()
    assert len(ids) == 4
    assert "CNC-01" in ids

    cnc = get_machine_thresholds("CNC-01")
    assert cnc.temp_critical_c > cnc.temp_warning_c
    assert cnc.vibration_critical_mm_s > cnc.vibration_warning_mm_s

    all_machines = get_all_machine_thresholds()
    all_machines.pop("CNC-01")
    assert "CNC-01" in get_all_machine_thresholds()


def test_unknown_machine_threshold_raises_key_error() -> None:
    with pytest.raises(KeyError, match="UNKNOWN-99"):
        get_machine_thresholds("UNKNOWN-99")


def test_machine_thresholds_reject_invalid_ordering() -> None:
    with pytest.raises(ValidationError, match="temp_critical_c"):
        MachineThresholds(
            machine_id="TEST-01",
            name="Test Machine",
            machine_type="test",
            temp_warning_c=80.0,
            temp_critical_c=80.0,
            vibration_warning_mm_s=3.0,
            vibration_critical_mm_s=5.0,
        )

    with pytest.raises(ValidationError, match="vibration_critical_mm_s"):
        MachineThresholds(
            machine_id="TEST-01",
            name="Test Machine",
            machine_type="test",
            temp_warning_c=70.0,
            temp_critical_c=90.0,
            vibration_warning_mm_s=6.0,
            vibration_critical_mm_s=4.0,
        )


def test_sensor_reading_validation() -> None:
    reading = SensorReading(
        machine_id="CNC-01",
        temperature_c=68.5,
        vibration_mm_s=2.1,
        rpm=3200.0,
        status=MachineStatus.NORMAL,
    )
    assert reading.machine_id == "CNC-01"

    with pytest.raises(ValidationError):
        SensorReading(machine_id="CNC-01", temperature_c=68.5, vibration_mm_s=-1.0)

    with pytest.raises(ValidationError):
        SensorReading(
            machine_id="CNC-01",
            temperature_c=68.5,
            vibration_mm_s=2.1,
            unexpected_field="nope",  # type: ignore[call-arg]
        )


def test_monitoring_result_alert_consistency() -> None:
    reading = SensorReading(machine_id="CNC-01", temperature_c=95.0, vibration_mm_s=3.0)
    alert = _make_sample_alert()

    ok = MonitoringResult(reading=reading, is_anomaly=True, alert=alert)
    assert ok.is_anomaly is True

    with pytest.raises(ValidationError, match="alert must be provided"):
        MonitoringResult(reading=reading, is_anomaly=True, alert=None)

    with pytest.raises(ValidationError, match="alert must be None"):
        MonitoringResult(reading=reading, is_anomaly=False, alert=alert)


def test_prediction_result_probability_bounds() -> None:
    pred = PredictionResult(
        incident_id="inc-1",
        likely_cause="Coolant pump degradation",
        failure_probability=0.82,
        urgency=Severity.CRITICAL,
        reasoning_summary="Temperature exceeded critical limit.",
        source=PredictionSource.DETERMINISTIC_FALLBACK,
    )
    assert pred.failure_probability == 0.82

    with pytest.raises(ValidationError):
        PredictionResult(
            incident_id="inc-1",
            likely_cause="Overload",
            failure_probability=1.5,
            urgency=Severity.WARNING,
            reasoning_summary="Invalid probability test.",
            source=PredictionSource.DETERMINISTIC_FALLBACK,
        )


def test_decision_proposal_enforces_human_approval_for_critical() -> None:
    valid = DecisionProposal(
        incident_id="inc-1",
        recommended_action="Emergency shutdown of CNC-01",
        risk_level=RiskLevel.CRITICAL,
        is_critical=True,
        requires_human_approval=True,
        rule_reason="Critical temperature threshold breached.",
    )
    assert valid.requires_human_approval is True

    with pytest.raises(ValidationError, match="requires_human_approval must be True"):
        DecisionProposal(
            incident_id="inc-1",
            recommended_action="Emergency shutdown of CNC-01",
            risk_level=RiskLevel.CRITICAL,
            is_critical=True,
            requires_human_approval=False,
            rule_reason="Should fail validation.",
        )


def test_execution_request_validates_matching_incident_ids() -> None:
    decision = DecisionProposal(
        incident_id="inc-1",
        recommended_action="Emergency shutdown",
        risk_level=RiskLevel.CRITICAL,
        is_critical=True,
        requires_human_approval=True,
        rule_reason="Rule match.",
    )
    wrong_approval = HumanApprovalDecision(
        incident_id="inc-other",
        approved=True,
        decided_by="supervisor-1",
    )

    with pytest.raises(ValidationError, match="approval.incident_id"):
        ExecutionRequest(
            incident_id="inc-1",
            decision=decision,
            approval=wrong_approval,
        )


def test_incident_active_state_dedup_key_and_timestamps() -> None:
    now = datetime.now(timezone.utc)
    incident = Incident(
        incident_id="inc-10",
        machine_id="OVEN-01",
        anomaly_type=AnomalyType.OVERHEAT,
        severity=Severity.WARNING,
        status=IncidentStatus.PENDING_APPROVAL,
        first_seen_at=now,
        last_seen_at=now + timedelta(seconds=10),
        latest_temperature_c=220.0,
        latest_vibration_mm_s=1.2,
    )
    assert incident.is_active is True
    assert incident.dedup_key == ("OVEN-01", AnomalyType.OVERHEAT)

    resolved = incident.model_copy(update={"status": IncidentStatus.RESOLVED})
    assert resolved.is_active is False

    with pytest.raises(ValidationError, match="last_seen_at"):
        Incident(
            incident_id="inc-11",
            machine_id="OVEN-01",
            anomaly_type=AnomalyType.OVERHEAT,
            severity=Severity.WARNING,
            first_seen_at=now,
            last_seen_at=now - timedelta(seconds=5),
            latest_temperature_c=220.0,
            latest_vibration_mm_s=1.2,
        )


def test_workflow_event_from_model_serializes_payload() -> None:
    alert = _make_sample_alert("PRESS-01")
    event = WorkflowEvent.from_model(
        machine_id="PRESS-01",
        incident_id="inc-42",
        agent_name=AgentName.MONITORING,
        event_type=EventType.ANOMALY_DETECTED,
        model=alert,
    )
    assert event.machine_id == "PRESS-01"
    assert event.incident_id == "inc-42"
    assert event.payload["anomaly_type"] == "OVERHEAT"
    assert isinstance(event.payload["detected_at"], str)
