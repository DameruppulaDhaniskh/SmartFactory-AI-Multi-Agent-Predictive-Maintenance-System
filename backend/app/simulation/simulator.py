"""Simulated factory sensor telemetry generator with optional fault injection."""

import random
from datetime import datetime, timezone
from enum import Enum

from app.core.machine_config import get_machine_thresholds, list_machine_ids
from app.schemas.incidents import Severity
from app.schemas.telemetry import MachineStatus, SensorReading


class FaultMode(str, Enum):
    """Supported synthetic fault conditions for workflow demonstrations."""

    NONE = "none"
    OVERHEAT = "overheat"
    HIGH_VIBRATION = "high_vibration"
    COMBINED = "combined"


# Nominal RPM ranges keyed by machine_type from machine_config.py.
_NOMINAL_RPM_RANGE: dict[str, tuple[float, float]] = {
    "cnc_mill": (2800.0, 3400.0),
    "hydraulic_press": (1100.0, 1450.0),
    "industrial_oven": (0.0, 0.0),
    "conveyor_motor": (1450.0, 1750.0),
}


class SensorSimulator:
    """Generates realistic normal or fault-injected SensorReading instances."""

    def __init__(self, rng: random.Random | None = None) -> None:
        self._rng = rng or random.Random()

    def generate_reading(
        self,
        machine_id: str,
        *,
        fault: FaultMode = FaultMode.NONE,
        severity: Severity = Severity.CRITICAL,
        timestamp: datetime | None = None,
    ) -> SensorReading:
        """Emit one validated sensor reading for a configured machine."""
        thresholds = get_machine_thresholds(machine_id)
        ts = timestamp or datetime.now(timezone.utc)

        # Normal operating baseline stays comfortably below warning limits.
        temperature = self._rng.uniform(
            thresholds.temp_warning_c * 0.68,
            thresholds.temp_warning_c * 0.86,
        )
        vibration = self._rng.uniform(
            thresholds.vibration_warning_mm_s * 0.35,
            thresholds.vibration_warning_mm_s * 0.65,
        )

        rpm_low, rpm_high = _NOMINAL_RPM_RANGE.get(
            thresholds.machine_type, (1000.0, 1500.0)
        )
        rpm = self._rng.uniform(rpm_low, rpm_high) if rpm_high > 0 else 0.0

        # Apply synthetic fault if requested.
        if fault in (FaultMode.OVERHEAT, FaultMode.COMBINED):
            temperature = self._fault_value(
                thresholds.temp_warning_c,
                thresholds.temp_critical_c,
                severity,
                critical_margin=1.08,
            )
        if fault in (FaultMode.HIGH_VIBRATION, FaultMode.COMBINED):
            vibration = self._fault_value(
                thresholds.vibration_warning_mm_s,
                thresholds.vibration_critical_mm_s,
                severity,
                critical_margin=1.18,
            )

        status = self._reading_status(fault, severity)

        return SensorReading(
            machine_id=machine_id,
            timestamp=ts,
            temperature_c=round(temperature, 2),
            vibration_mm_s=round(vibration, 2),
            rpm=round(rpm, 1),
            status=status,
        )

    def generate_batch(
        self,
        fault_map: dict[str, tuple[FaultMode, Severity]] | None = None,
    ) -> list[SensorReading]:
        """Emit one reading for every configured machine."""
        active_faults = fault_map or {}
        readings: list[SensorReading] = []
        for machine_id in list_machine_ids():
            fault, severity = active_faults.get(
                machine_id, (FaultMode.NONE, Severity.CRITICAL)
            )
            readings.append(
                self.generate_reading(machine_id, fault=fault, severity=severity)
            )
        return readings

    def _fault_value(
        self,
        warning_limit: float,
        critical_limit: float,
        severity: Severity,
        *,
        critical_margin: float,
    ) -> float:
        gap = critical_limit - warning_limit
        if severity == Severity.WARNING:
            # Stay strictly between warning and critical thresholds.
            return self._rng.uniform(
                warning_limit + gap * 0.15,
                warning_limit + gap * 0.75,
            )
        return self._rng.uniform(
            critical_limit * 1.01,
            critical_limit * critical_margin,
        )

    @staticmethod
    def _reading_status(fault: FaultMode, severity: Severity) -> MachineStatus:
        if fault == FaultMode.NONE:
            return MachineStatus.NORMAL
        if severity == Severity.WARNING:
            return MachineStatus.WARNING
        return MachineStatus.CRITICAL
