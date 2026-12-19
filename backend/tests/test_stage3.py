"""Stage 3 tests for LangChain NemotronClient, LCEL agents, and WorkflowOrchestrator."""

import random
from datetime import datetime
from typing import Any

import pytest
from langchain_core.messages import AIMessage
from langchain_core.runnables import Runnable, RunnableLambda
from pydantic import SecretStr

from app.agents.decision import DecisionAgent
from app.agents.execution import ExecutionAgent
from app.agents.monitoring import MonitoringAgent
from app.agents.predictive import PredictiveAgent
from app.core.config import Settings
from app.orchestrator.workflow import WorkflowOrchestrator
from app.rules.safety_rules import evaluate_reading
from app.schemas.agents import (
    DecisionProposal,
    ExecutionOutcome,
    ExecutionRequest,
    PredictionSource,
)
from app.schemas.events import EventType, WorkflowEvent
from app.schemas.incidents import (
    AnomalyType,
    HumanApprovalDecision,
    Incident,
    IncidentStatus,
    RiskLevel,
    Severity,
)
from app.schemas.telemetry import SensorReading
from app.services.dedup import IncidentDeduplicator
from app.services.llm_client import LLMPredictionPayload, NemotronClient
from app.simulation.simulator import FaultMode, SensorSimulator


class InMemoryReadingRepo:
    def __init__(self) -> None:
        self.items: list[SensorReading] = []

    def save(self, reading: SensorReading) -> SensorReading:
        self.items.append(reading)
        return reading


class InMemoryIncidentRepo:
    def __init__(self) -> None:
        self.items: dict[str, Incident] = {}

    def find_active(
        self, machine_id: str, anomaly_type: AnomalyType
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
        self.items[incident.incident_id] = incident
        return incident

    def get_by_id(self, incident_id: str) -> Incident | None:
        return self.items.get(incident_id)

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

    def update_status(
        self, incident_id: str, status: IncidentStatus
    ) -> Incident | None:
        current = self.items.get(incident_id)
        if current is None:
            return None
        updated = current.model_copy(update={"status": status})
        self.items[incident_id] = updated
        return updated

    def record_approval(
        self,
        incident_id: str,
        approval: HumanApprovalDecision,
        new_status: IncidentStatus,
    ) -> Incident | None:
        current = self.items.get(incident_id)
        if current is None:
            return None
        updated = current.model_copy(
            update={"approval": approval, "status": new_status}
        )
        self.items[incident_id] = updated
        return updated


class InMemoryEventRepo:
    def __init__(self) -> None:
        self.items: list[WorkflowEvent] = []

    def append(self, event: WorkflowEvent) -> WorkflowEvent:
        self.items.append(event)
        return event

    def list_events(
        self,
        *,
        machine_id: str | None = None,
        incident_id: str | None = None,
        limit: int = 100,
    ) -> list[WorkflowEvent]:
        filtered = [
            ev
            for ev in self.items
            if (machine_id is None or ev.machine_id == machine_id)
            and (incident_id is None or ev.incident_id == incident_id)
        ]
        return list(reversed(filtered))[:limit]


class FakeChatModelProvider:
    """Offline stand-in returning a RunnableLambda yielding AIMessage JSON."""

    def __init__(
        self,
        *,
        should_raise: bool = False,
        return_invalid: bool = False,
    ) -> None:
        self.call_count = 0
        self.last_prompt_value: Any = None
        self.should_raise = should_raise
        self.return_invalid = return_invalid

    def get_model(self) -> Runnable[Any, Any]:
        def _fake_invoke(prompt_value: Any) -> AIMessage:
            self.call_count += 1
            self.last_prompt_value = prompt_value
            if self.should_raise:
                raise TimeoutError("Simulated Nemotron timeout")
            if self.return_invalid:
                return AIMessage(content='{"unexpected": "payload"}')
            return AIMessage(
                content=(
                    '```json\n'
                    '{"likely_cause": "Bearing lubrication degradation", '
                    '"failure_probability": 0.86, '
                    '"urgency": "CRITICAL", '
                    '"reasoning_summary": "LCEL mock analysis triggered by threshold breach."}\n'
                    '```'
                )
            )

        return RunnableLambda(_fake_invoke, name="fake_nemotron_chat")


def _build_orchestrator(
    llm: FakeChatModelProvider | None = None,
) -> tuple[
    WorkflowOrchestrator,
    FakeChatModelProvider,
    InMemoryReadingRepo,
    InMemoryIncidentRepo,
    InMemoryEventRepo,
]:
    fake_llm = llm or FakeChatModelProvider()
    readings = InMemoryReadingRepo()
    incidents = InMemoryIncidentRepo()
    events = InMemoryEventRepo()

    orchestrator = WorkflowOrchestrator(
        monitoring_agent=MonitoringAgent(),
        predictive_agent=PredictiveAgent(fake_llm),
        decision_agent=DecisionAgent(),
        execution_agent=ExecutionAgent(),
        deduplicator=IncidentDeduplicator(incidents),
        reading_repo=readings,
        incident_repo=incidents,
        event_repo=events,
    )
    return orchestrator, fake_llm, readings, incidents, events


# --- Core safety, LCEL & cost-control tests ---


def test_normal_reading_skips_llm_and_records_events() -> None:
    orchestrator, llm, readings, incidents, events = _build_orchestrator()
    sim = SensorSimulator(rng=random.Random(10))
    normal_reading = sim.generate_reading("CNC-01", fault=FaultMode.NONE)

    outcome = orchestrator.process_reading(normal_reading)
    assert outcome.stage == "NORMAL"
    assert outcome.incident is None
    assert llm.call_count == 0
    assert len(readings.items) == 1
    assert len(incidents.items) == 0
    assert [e.event_type for e in events.items] == [
        EventType.READING_RECEIVED,
        EventType.NORMAL_CLEARED,
    ]


def test_duplicate_active_anomaly_skips_repeated_llm_calls() -> None:
    orchestrator, llm, _, incidents, events = _build_orchestrator()
    sim = SensorSimulator(rng=random.Random(21))

    fault_1 = sim.generate_reading(
        "CNC-01", fault=FaultMode.OVERHEAT, severity=Severity.CRITICAL
    )
    fault_2 = sim.generate_reading(
        "CNC-01", fault=FaultMode.OVERHEAT, severity=Severity.CRITICAL
    )
    fault_3 = sim.generate_reading(
        "CNC-01", fault=FaultMode.OVERHEAT, severity=Severity.CRITICAL
    )

    first = orchestrator.process_reading(fault_1)
    second = orchestrator.process_reading(fault_2)
    third = orchestrator.process_reading(fault_3)

    assert first.stage == IncidentStatus.PENDING_APPROVAL.value
    assert second.duplicate_suppressed is True
    assert third.duplicate_suppressed is True
    assert llm.call_count == 1
    assert len(incidents.items) == 1

    # Confirm the LCEL ChatPromptTemplate rendered real machine context.
    rendered = llm.last_prompt_value.to_string()
    assert "CNC-01" in rendered
    assert "OVERHEAT" in rendered

    tracked = next(iter(incidents.items.values()))
    assert tracked.occurrence_count == 3
    suppressed_events = [
        e for e in events.items if e.event_type == EventType.DUPLICATE_SUPPRESSED
    ]
    assert len(suppressed_events) == 2


def test_execution_agent_blocks_critical_action_without_approved_true() -> None:
    agent = ExecutionAgent()
    exec_runnable = agent.as_runnable()
    decision = DecisionProposal(
        incident_id="inc-gate-1",
        recommended_action="Emergency halt of CNC-01",
        risk_level=RiskLevel.CRITICAL,
        is_critical=True,
        requires_human_approval=True,
        rule_reason="Critical vibration threshold breached.",
    )

    # No approval supplied -> hard block.
    blocked = exec_runnable.invoke(
        ExecutionRequest(incident_id="inc-gate-1", decision=decision, approval=None)
    )
    assert blocked.executed is False
    assert blocked.outcome == ExecutionOutcome.BLOCKED_AWAITING_APPROVAL

    # Explicit rejection -> hard block.
    rejected = exec_runnable.invoke(
        ExecutionRequest(
            incident_id="inc-gate-1",
            decision=decision,
            approval=HumanApprovalDecision(
                incident_id="inc-gate-1",
                approved=False,
                decided_by="supervisor-a",
            ),
        )
    )
    assert rejected.executed is False
    assert rejected.outcome == ExecutionOutcome.REJECTED_BY_HUMAN

    # Explicit approved=True -> simulated execution proceeds.
    executed = exec_runnable.invoke(
        ExecutionRequest(
            incident_id="inc-gate-1",
            decision=decision,
            approval=HumanApprovalDecision(
                incident_id="inc-gate-1",
                approved=True,
                decided_by="supervisor-a",
            ),
        )
    )
    assert executed.executed is True
    assert executed.outcome == ExecutionOutcome.SIMULATED_SUCCESS


# --- End-to-end orchestrator workflow tests ---


def test_end_to_end_critical_pipeline_pause_approve_execute() -> None:
    orchestrator, llm, _, incidents, events = _build_orchestrator()
    sim = SensorSimulator(rng=random.Random(33))
    fault = sim.generate_reading(
        "PRESS-01", fault=FaultMode.COMBINED, severity=Severity.CRITICAL
    )

    paused = orchestrator.process_reading(fault)
    assert paused.stage == IncidentStatus.PENDING_APPROVAL.value
    assert paused.incident is not None
    assert paused.prediction is not None
    assert paused.prediction.source == PredictionSource.NEMOTRON
    assert paused.decision is not None
    assert paused.decision.requires_human_approval is True
    assert paused.execution is None
    assert llm.call_count == 1

    incident_id = paused.incident.incident_id
    approval = HumanApprovalDecision(
        incident_id=incident_id,
        approved=True,
        decided_by="plant-director",
        comment="Confirmed on floor camera, proceed.",
    )
    completed = orchestrator.submit_approval(approval)

    assert completed.stage == IncidentStatus.RESOLVED.value
    assert completed.execution is not None
    assert completed.execution.executed is True
    assert completed.execution.outcome == ExecutionOutcome.SIMULATED_SUCCESS
    assert incidents.items[incident_id].status == IncidentStatus.RESOLVED

    event_types = [e.event_type for e in events.items]
    assert event_types == [
        EventType.READING_RECEIVED,
        EventType.ANOMALY_DETECTED,
        EventType.PREDICTION_GENERATED,
        EventType.DECISION_PROPOSED,
        EventType.APPROVAL_REQUIRED,
        EventType.HUMAN_APPROVED,
        EventType.ACTION_EXECUTED,
    ]


def test_end_to_end_reject_keeps_action_unexecuted_and_blocks_reapproval() -> None:
    orchestrator, _, _, incidents, events = _build_orchestrator()
    sim = SensorSimulator(rng=random.Random(44))
    fault = sim.generate_reading(
        "OVEN-01", fault=FaultMode.OVERHEAT, severity=Severity.CRITICAL
    )

    paused = orchestrator.process_reading(fault)
    assert paused.incident is not None
    incident_id = paused.incident.incident_id

    rejected = orchestrator.submit_approval(
        HumanApprovalDecision(
            incident_id=incident_id,
            approved=False,
            decided_by="shift-lead",
            comment="Sensor calibration check in progress.",
        )
    )
    assert rejected.stage == IncidentStatus.REJECTED.value
    assert rejected.execution is not None
    assert rejected.execution.executed is False
    assert rejected.execution.outcome == ExecutionOutcome.REJECTED_BY_HUMAN
    assert incidents.items[incident_id].status == IncidentStatus.REJECTED
    assert events.items[-2].event_type == EventType.HUMAN_REJECTED
    assert events.items[-1].event_type == EventType.ACTION_BLOCKED

    with pytest.raises(ValueError, match="PENDING_APPROVAL"):
        orchestrator.submit_approval(
            HumanApprovalDecision(
                incident_id=incident_id,
                approved=True,
                decided_by="shift-lead",
            )
        )


def test_single_metric_warning_auto_executes_without_pause() -> None:
    orchestrator, llm, _, _, events = _build_orchestrator()
    sim = SensorSimulator(rng=random.Random(55))
    warning = sim.generate_reading(
        "CONV-01", fault=FaultMode.HIGH_VIBRATION, severity=Severity.WARNING
    )

    outcome = orchestrator.process_reading(warning)
    assert outcome.stage == IncidentStatus.RESOLVED.value
    assert outcome.decision is not None
    assert outcome.decision.requires_human_approval is False
    assert outcome.execution is not None
    assert outcome.execution.executed is True
    assert llm.call_count == 1
    assert EventType.APPROVAL_REQUIRED not in [e.event_type for e in events.items]


def test_orchestrator_recovers_decision_from_event_history_without_cache() -> None:
    orchestrator, _, _, _, _ = _build_orchestrator()
    sim = SensorSimulator(rng=random.Random(66))
    fault = sim.generate_reading(
        "CNC-01", fault=FaultMode.HIGH_VIBRATION, severity=Severity.CRITICAL
    )

    paused = orchestrator.process_reading(fault)
    assert paused.incident is not None

    # Simulate process restart losing in-memory decision cache.
    orchestrator._pending_decisions.clear()

    resumed = orchestrator.submit_approval(
        HumanApprovalDecision(
            incident_id=paused.incident.incident_id,
            approved=True,
            decided_by="maintenance-lead",
        )
    )
    assert resumed.stage == IncidentStatus.RESOLVED.value
    assert resumed.execution is not None and resumed.execution.executed is True


def test_predictive_fallback_on_timeout_and_invalid_output() -> None:
    sim = SensorSimulator(rng=random.Random(77))
    fault = sim.generate_reading(
        "CNC-01", fault=FaultMode.OVERHEAT, severity=Severity.CRITICAL
    )

    # Timeout -> single call, clean deterministic fallback + LLM_FALLBACK_USED event.
    orch_timeout, llm_timeout, _, _, events_timeout = _build_orchestrator(
        llm=FakeChatModelProvider(should_raise=True)
    )
    outcome_timeout = orch_timeout.process_reading(fault)
    assert llm_timeout.call_count == 1
    assert outcome_timeout.prediction is not None
    assert outcome_timeout.prediction.source == PredictionSource.DETERMINISTIC_FALLBACK
    assert EventType.LLM_FALLBACK_USED in [e.event_type for e in events_timeout.items]

    # Invalid structured output -> validation fails cleanly and falls back.
    orch_invalid, llm_invalid, _, _, events_invalid = _build_orchestrator(
        llm=FakeChatModelProvider(return_invalid=True)
    )
    outcome_invalid = orch_invalid.process_reading(fault)
    assert llm_invalid.call_count == 1
    assert outcome_invalid.prediction is not None
    assert outcome_invalid.prediction.source == PredictionSource.DETERMINISTIC_FALLBACK
    assert EventType.LLM_FALLBACK_USED in [e.event_type for e in events_invalid.items]


# --- LangChain NemotronClient tests ---


def test_nemotron_client_lazy_init_and_parser_pipeline() -> None:
    factory_calls = 0

    def fake_factory(_settings: Settings) -> Runnable[Any, Any]:
        nonlocal factory_calls
        factory_calls += 1
        return RunnableLambda(
            lambda _prompt: AIMessage(
                content=(
                    '{"likely_cause": "Coolant pump cavitation", '
                    '"failure_probability": 0.77, '
                    '"urgency": "CRITICAL", '
                    '"reasoning_summary": "Returned from fake ChatNVIDIA parser chain."}'
                )
            )
        )

    settings = Settings(_env_file=None, nvidia_api_key=SecretStr("nvapi-test-key"))
    client = NemotronClient(settings=settings, model_factory=fake_factory)  # type: ignore[arg-type]

    # No model instantiation happens until actually requested.
    assert factory_calls == 0

    sim = SensorSimulator(rng=random.Random(88))
    alert = evaluate_reading(sim.generate_reading("CNC-01", fault=FaultMode.OVERHEAT))
    assert alert is not None

    agent = PredictiveAgent(client)
    result = agent.analyze("inc-lc-1", alert)

    assert factory_calls == 1
    assert result.source == PredictionSource.NEMOTRON
    assert result.incident_id == "inc-lc-1"
    assert result.likely_cause == "Coolant pump cavitation"


def test_nemotron_client_returns_none_when_unconfigured_or_init_fails() -> None:
    factory_calls = 0

    def failing_factory(_settings: Settings) -> Any:
        nonlocal factory_calls
        factory_calls += 1
        raise ConnectionError("Offline during /v1/models probe")

    # Missing key never calls model_factory.
    no_key_client = NemotronClient(
        settings=Settings(_env_file=None, nvidia_api_key=None),
        model_factory=failing_factory,
    )
    assert no_key_client.get_model() is None
    assert factory_calls == 0

    # Placeholder key never calls model_factory.
    placeholder_client = NemotronClient(
        settings=Settings(
            _env_file=None,
            nvidia_api_key=SecretStr("your_nvidia_api_key_here"),
        ),
        model_factory=failing_factory,
    )
    assert placeholder_client.get_model() is None
    assert factory_calls == 0

    # Offline init failure returns None cleanly so PredictiveAgent falls back.
    offline_client = NemotronClient(
        settings=Settings(_env_file=None, nvidia_api_key=SecretStr("nvapi-test-key")),
        model_factory=failing_factory,
    )
    assert offline_client.get_model() is None
    assert factory_calls == 1
