"""Deterministic safety-critical rules for telemetry evaluation and risk gating.

This module intentionally contains zero LLM calls. Safety-critical decisions
must always remain reproducible and auditable in plain Python.
"""

from app.core.machine_config import get_machine_thresholds
from app.schemas.agents import AnomalyAlert, PredictionResult, PredictionSource
from app.schemas.incidents import AnomalyType, RiskLevel, Severity
from app.schemas.telemetry import SensorReading


def evaluate_reading(reading: SensorReading) -> AnomalyAlert | None:
    """Compare a SensorReading against its machine-specific thresholds.

    Returns an AnomalyAlert on warning/critical breach, or None if normal.
    """
    thresholds = get_machine_thresholds(reading.machine_id)

    temp_critical = reading.temperature_c >= thresholds.temp_critical_c
    temp_warning = reading.temperature_c >= thresholds.temp_warning_c
    vib_critical = reading.vibration_mm_s >= thresholds.vibration_critical_mm_s
    vib_warning = reading.vibration_mm_s >= thresholds.vibration_warning_mm_s

    breached_metrics: list[str] = []
    if temp_warning:
        breached_metrics.append("temperature_c")
    if vib_warning:
        breached_metrics.append("vibration_mm_s")

    if not breached_metrics:
        return None

    if temp_warning and vib_warning:
        anomaly_type = AnomalyType.COMBINED
    elif temp_warning:
        anomaly_type = AnomalyType.OVERHEAT
    else:
        anomaly_type = AnomalyType.HIGH_VIBRATION

    severity = (
        Severity.CRITICAL if (temp_critical or vib_critical) else Severity.WARNING
    )

    return AnomalyAlert(
        machine_id=reading.machine_id,
        anomaly_type=anomaly_type,
        severity=severity,
        breached_metrics=breached_metrics,
        observed_temperature_c=reading.temperature_c,
        observed_vibration_mm_s=reading.vibration_mm_s,
        warning_threshold_temp_c=thresholds.temp_warning_c,
        critical_threshold_temp_c=thresholds.temp_critical_c,
        warning_threshold_vibration_mm_s=thresholds.vibration_warning_mm_s,
        critical_threshold_vibration_mm_s=thresholds.vibration_critical_mm_s,
        detected_at=reading.timestamp,
    )


def classify_risk(alert: AnomalyAlert) -> tuple[RiskLevel, bool, bool, str]:
    """Deterministically classify risk level and human-approval requirement.

    Returns (risk_level, is_critical, requires_human_approval, rule_reason).
    """
    if alert.severity == Severity.CRITICAL:
        metrics = ", ".join(alert.breached_metrics)
        return (
            RiskLevel.CRITICAL,
            True,
            True,
            f"Critical threshold breached on {metrics} for {alert.machine_id}; "
            "human approval is mandatory before any critical action.",
        )

    if alert.anomaly_type == AnomalyType.COMBINED:
        return (
            RiskLevel.CRITICAL,
            True,
            True,
            f"Simultaneous temperature and vibration warnings on {alert.machine_id}; "
            "treated as safety-critical pending human approval.",
        )

    metric = alert.breached_metrics[0]
    return (
        RiskLevel.MEDIUM,
        False,
        False,
        f"Single-metric warning on {metric} for {alert.machine_id}; "
        "safe for automated inspection ticket and operator alert.",
    )


def is_safety_critical(alert: AnomalyAlert) -> bool:
    """Return True when deterministic rules mark an alert as safety-critical."""
    _, is_critical, _, _ = classify_risk(alert)
    return is_critical


def build_fallback_prediction(
    incident_id: str,
    alert: AnomalyAlert,
) -> PredictionResult:
    """Produce a safe deterministic prediction when Nemotron is unavailable."""
    causes = {
        AnomalyType.OVERHEAT: "Possible cooling failure, thermal overload, or friction buildup",
        AnomalyType.HIGH_VIBRATION: "Possible bearing wear, shaft misalignment, or loose mounting",
        AnomalyType.COMBINED: "Possible severe mechanical seizure or combined lubrication/cooling failure",
    }

    if alert.severity == Severity.CRITICAL:
        probability = 0.88 if alert.anomaly_type == AnomalyType.COMBINED else 0.78
    else:
        probability = 0.62 if alert.anomaly_type == AnomalyType.COMBINED else 0.42

    summary = (
        f"Deterministic fallback for {alert.machine_id}: {alert.anomaly_type.value} "
        f"at {alert.severity.value} severity "
        f"(temp={alert.observed_temperature_c}C, "
        f"vibration={alert.observed_vibration_mm_s} mm/s)."
    )

    return PredictionResult(
        incident_id=incident_id,
        likely_cause=causes[alert.anomaly_type],
        failure_probability=probability,
        urgency=alert.severity,
        reasoning_summary=summary,
        source=PredictionSource.DETERMINISTIC_FALLBACK,
    )
