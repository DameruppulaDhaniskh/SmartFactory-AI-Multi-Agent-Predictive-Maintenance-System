"""Machine-specific temperature and vibration threshold configuration."""

from app.schemas.telemetry import MachineThresholds

# Single source of truth for deterministic monitoring limits per machine.
_MACHINE_THRESHOLDS: dict[str, MachineThresholds] = {
    "CNC-01": MachineThresholds(
        machine_id="CNC-01",
        name="CNC Mill #1",
        machine_type="cnc_mill",
        temp_warning_c=75.0,
        temp_critical_c=90.0,
        vibration_warning_mm_s=4.5,
        vibration_critical_mm_s=7.5,
    ),
    "PRESS-01": MachineThresholds(
        machine_id="PRESS-01",
        name="Hydraulic Press #1",
        machine_type="hydraulic_press",
        temp_warning_c=65.0,
        temp_critical_c=80.0,
        vibration_warning_mm_s=6.0,
        vibration_critical_mm_s=10.0,
    ),
    "OVEN-01": MachineThresholds(
        machine_id="OVEN-01",
        name="Industrial Oven #1",
        machine_type="industrial_oven",
        temp_warning_c=210.0,
        temp_critical_c=240.0,
        vibration_warning_mm_s=2.5,
        vibration_critical_mm_s=5.0,
    ),
    "CONV-01": MachineThresholds(
        machine_id="CONV-01",
        name="Conveyor Motor #1",
        machine_type="conveyor_motor",
        temp_warning_c=60.0,
        temp_critical_c=75.0,
        vibration_warning_mm_s=3.5,
        vibration_critical_mm_s=6.5,
    ),
}


def get_machine_thresholds(machine_id: str) -> MachineThresholds:
    """Return validated thresholds for a given machine ID.

    Raises KeyError with a clear message if the machine is not configured.
    """
    if machine_id not in _MACHINE_THRESHOLDS:
        available = ", ".join(sorted(_MACHINE_THRESHOLDS))
        raise KeyError(
            f"Unknown machine_id '{machine_id}'. Available machines: {available}"
        )
    return _MACHINE_THRESHOLDS[machine_id]


def list_machine_ids() -> list[str]:
    """Return all configured machine IDs in stable order."""
    return list(_MACHINE_THRESHOLDS.keys())


def get_all_machine_thresholds() -> dict[str, MachineThresholds]:
    """Return a shallow copy of all machine thresholds to prevent mutation."""
    return dict(_MACHINE_THRESHOLDS)
