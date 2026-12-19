"""Telemetry and machine threshold schemas."""

from datetime import datetime, timezone
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field, model_validator


class MachineStatus(str, Enum):
    """High-level operating status of a simulated machine."""

    NORMAL = "NORMAL"
    WARNING = "WARNING"
    CRITICAL = "CRITICAL"
    OFFLINE = "OFFLINE"


class MachineThresholds(BaseModel):
    """Deterministic warning and critical sensor limits for a machine."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    machine_id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    machine_type: str = Field(min_length=1)
    temp_warning_c: float
    temp_critical_c: float
    vibration_warning_mm_s: float = Field(ge=0.0)
    vibration_critical_mm_s: float = Field(gt=0.0)

    @model_validator(mode="after")
    def validate_threshold_ordering(self) -> "MachineThresholds":
        if self.temp_critical_c <= self.temp_warning_c:
            raise ValueError("temp_critical_c must be greater than temp_warning_c")
        if self.vibration_critical_mm_s <= self.vibration_warning_mm_s:
            raise ValueError(
                "vibration_critical_mm_s must be greater than vibration_warning_mm_s"
            )
        return self


class SensorReading(BaseModel):
    """Single validated sensor reading emitted for a factory machine."""

    model_config = ConfigDict(extra="forbid")

    machine_id: str = Field(min_length=1)
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    temperature_c: float = Field(ge=-50.0, le=500.0)
    vibration_mm_s: float = Field(ge=0.0, le=200.0)
    rpm: float | None = Field(default=None, ge=0.0)
    status: MachineStatus = MachineStatus.NORMAL
