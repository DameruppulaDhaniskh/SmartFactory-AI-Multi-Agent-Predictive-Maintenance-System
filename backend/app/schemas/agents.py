"""Structured Pydantic contracts exchanged between the 4 AI agents."""

from datetime import datetime, timezone
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.incidents import (
    AnomalyType,
    HumanApprovalDecision,
    RiskLevel,
    Severity,
)
from app.schemas.telemetry import SensorReading


class AnomalyAlert(BaseModel):
    """Structured anomaly raised by the Monitoring Agent on threshold breach."""

    model_config = ConfigDict(extra="forbid")

    machine_id: str = Field(min_length=1)
    anomaly_type: AnomalyType
    severity: Severity
    breached_metrics: list[str] = Field(min_length=1)
    observed_temperature_c: float
    observed_vibration_mm_s: float = Field(ge=0.0)
    warning_threshold_temp_c: float
    critical_threshold_temp_c: float
    warning_threshold_vibration_mm_s: float = Field(ge=0.0)
    critical_threshold_vibration_mm_s: float = Field(gt=0.0)
    detected_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class MonitoringResult(BaseModel):
    """Output of Agent 1 (Monitoring Agent)."""

    model_config = ConfigDict(extra="forbid")

    reading: SensorReading
    is_anomaly: bool
    alert: AnomalyAlert | None = None
    evaluated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    @model_validator(mode="after")
    def validate_alert_consistency(self) -> "MonitoringResult":
        if self.is_anomaly and self.alert is None:
            raise ValueError("alert must be provided when is_anomaly is True")
        if not self.is_anomaly and self.alert is not None:
            raise ValueError("alert must be None when is_anomaly is False")
        return self


class PredictionSource(str, Enum):
    """Origin of a predictive analysis result."""

    NEMOTRON = "nemotron"
    DETERMINISTIC_FALLBACK = "deterministic_fallback"


class PredictionResult(BaseModel):
    """Output of Agent 2 (Predictive Intelligence Agent)."""

    model_config = ConfigDict(extra="forbid")

    incident_id: str = Field(min_length=1)
    likely_cause: str = Field(min_length=1)
    failure_probability: float = Field(ge=0.0, le=1.0)
    urgency: Severity
    reasoning_summary: str = Field(min_length=1)
    source: PredictionSource
    generated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class DecisionProposal(BaseModel):
    """Output of Agent 3 (Decision-Making Agent)."""

    model_config = ConfigDict(extra="forbid")

    incident_id: str = Field(min_length=1)
    recommended_action: str = Field(min_length=1)
    risk_level: RiskLevel
    is_critical: bool
    requires_human_approval: bool
    rule_reason: str = Field(min_length=1)
    decided_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    @model_validator(mode="after")
    def enforce_critical_approval_rule(self) -> "DecisionProposal":
        # Safety invariant: critical proposals must always require human approval.
        if (self.is_critical or self.risk_level == RiskLevel.CRITICAL) and not (
            self.requires_human_approval
        ):
            raise ValueError(
                "requires_human_approval must be True for critical decisions"
            )
        return self


class ExecutionOutcome(str, Enum):
    """Outcome reported by the Execution Agent."""

    EXECUTED = "EXECUTED"
    SIMULATED_SUCCESS = "SIMULATED_SUCCESS"
    BLOCKED_AWAITING_APPROVAL = "BLOCKED_AWAITING_APPROVAL"
    REJECTED_BY_HUMAN = "REJECTED_BY_HUMAN"
    FAILED = "FAILED"


class ExecutionRequest(BaseModel):
    """Input passed to Agent 4 (Execution Agent)."""

    model_config = ConfigDict(extra="forbid")

    incident_id: str = Field(min_length=1)
    decision: DecisionProposal
    approval: HumanApprovalDecision | None = None

    @model_validator(mode="after")
    def validate_matching_incident_ids(self) -> "ExecutionRequest":
        if self.decision.incident_id != self.incident_id:
            raise ValueError("decision.incident_id must match incident_id")
        if self.approval is not None and self.approval.incident_id != self.incident_id:
            raise ValueError("approval.incident_id must match incident_id")
        return self


class ExecutionResult(BaseModel):
    """Output of Agent 4 (Execution Agent)."""

    model_config = ConfigDict(extra="forbid")

    incident_id: str = Field(min_length=1)
    action_taken: str = Field(min_length=1)
    executed: bool
    outcome: ExecutionOutcome
    message: str = Field(min_length=1)
    completed_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
