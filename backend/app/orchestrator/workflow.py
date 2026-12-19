"""Central workflow orchestrator coordinating the 4 AI agents via LangChain Runnables.

Owns:
- Sequential handoff of validated Pydantic models between agents.
- Composing Predictive -> Decision as a LangChain LCEL pipeline (`|`).
- Active-incident deduplication before calling PredictiveAgent / Nemotron.
- Workflow state transitions and simple fallback handling.
- Append-only WorkflowEvent recording for every step.
- Pausing critical workflows for explicit human approval and resuming safely.
"""

from datetime import datetime
from typing import Protocol

from langchain_core.runnables import Runnable, RunnableLambda
from pydantic import BaseModel, ConfigDict

from app.agents.decision import DecisionAgent, DecisionRequest
from app.agents.execution import ExecutionAgent
from app.agents.monitoring import MonitoringAgent
from app.agents.predictive import PredictiveAgent, PredictionRequest
from app.core.logging import get_logger
from app.schemas.agents import (
    AnomalyAlert,
    DecisionProposal,
    ExecutionRequest,
    ExecutionResult,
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
    Severity,
)
from app.schemas.telemetry import SensorReading
from app.services.dedup import IncidentDeduplicator

logger = get_logger(__name__)


class ReadingStore(Protocol):
    def save(self, reading: SensorReading) -> SensorReading: ...


class IncidentWorkflowStore(Protocol):
    def find_active(
        self, machine_id: str, anomaly_type: AnomalyType
    ) -> Incident | None: ...

    def create(self, incident: Incident) -> Incident: ...

    def get_by_id(self, incident_id: str) -> Incident | None: ...

    def update_occurrence(
        self,
        incident_id: str,
        *,
        temperature_c: float,
        vibration_mm_s: float,
        severity: Severity,
        seen_at: datetime,
    ) -> Incident | None: ...

    def update_status(
        self, incident_id: str, status: IncidentStatus
    ) -> Incident | None: ...

    def record_approval(
        self,
        incident_id: str,
        approval: HumanApprovalDecision,
        new_status: IncidentStatus,
    ) -> Incident | None: ...


class EventStore(Protocol):
    def append(self, event: WorkflowEvent) -> WorkflowEvent: ...

    def list_events(
        self,
        *,
        machine_id: str | None = None,
        incident_id: str | None = None,
        limit: int = 100,
    ) -> list[WorkflowEvent]: ...


class _AnalysisContext(BaseModel):
    """Typed envelope passed through the Predictive | Decision LCEL pipeline."""

    model_config = ConfigDict(extra="forbid")

    incident: Incident
    alert: AnomalyAlert
    prediction: PredictionResult | None = None
    decision: DecisionProposal | None = None


class WorkflowOutcome(BaseModel):
    """Structured summary returned after processing a reading or human approval."""

    model_config = ConfigDict(extra="forbid")

    machine_id: str
    stage: str
    duplicate_suppressed: bool = False
    incident: Incident | None = None
    monitoring: MonitoringResult | None = None
    prediction: PredictionResult | None = None
    decision: DecisionProposal | None = None
    execution: ExecutionResult | None = None


class WorkflowOrchestrator:
    """Coordinates Monitoring -> Dedup -> (Predictive | Decision) -> Execution."""

    def __init__(
        self,
        *,
        monitoring_agent: MonitoringAgent,
        predictive_agent: PredictiveAgent,
        decision_agent: DecisionAgent,
        execution_agent: ExecutionAgent,
        deduplicator: IncidentDeduplicator,
        reading_repo: ReadingStore,
        incident_repo: IncidentWorkflowStore,
        event_repo: EventStore,
    ) -> None:
        self._dedup = deduplicator
        self._readings = reading_repo
        self._incidents = incident_repo
        self._events = event_repo
        self._pending_decisions: dict[str, DecisionProposal] = {}

        # Agent steps exposed as lightweight LangChain Runnables.
        self._monitor_step = monitoring_agent.as_runnable()
        self._predictive_step = predictive_agent.as_runnable()
        self._decision_step = decision_agent.as_runnable()
        self._execute_step = execution_agent.as_runnable()

        # LCEL pipeline invoked ONLY for new, deduplicated anomalies.
        self._analysis_chain: Runnable[_AnalysisContext, _AnalysisContext] = (
            RunnableLambda(self._run_predictive_step, name="predictive_stage")
            | RunnableLambda(self._run_decision_step, name="decision_stage")
        )

    def process_reading(self, reading: SensorReading) -> WorkflowOutcome:
        """Ingest one SensorReading and drive the agent workflow."""
        self._readings.save(reading)
        self._emit(
            machine_id=reading.machine_id,
            agent_name=AgentName.ORCHESTRATOR,
            event_type=EventType.READING_RECEIVED,
            model=reading,
        )

        # 1. Monitoring Agent (deterministic rules only; never calls LLM).
        monitoring = self._monitor_step.invoke(reading)
        if not monitoring.is_anomaly or monitoring.alert is None:
            self._emit(
                machine_id=reading.machine_id,
                agent_name=AgentName.MONITORING,
                event_type=EventType.NORMAL_CLEARED,
                model=monitoring,
            )
            return WorkflowOutcome(
                machine_id=reading.machine_id,
                stage="NORMAL",
                monitoring=monitoring,
            )

        alert = monitoring.alert

        # 2. Deduplication check BEFORE invoking the Predictive | Decision LCEL chain.
        dedup_result = self._dedup.process_alert(alert)
        incident = dedup_result.incident
        self._emit(
            machine_id=reading.machine_id,
            incident_id=incident.incident_id,
            agent_name=AgentName.MONITORING,
            event_type=EventType.ANOMALY_DETECTED,
            model=alert,
        )

        if dedup_result.is_duplicate or not dedup_result.should_analyze:
            self._emit(
                machine_id=reading.machine_id,
                incident_id=incident.incident_id,
                agent_name=AgentName.ORCHESTRATOR,
                event_type=EventType.DUPLICATE_SUPPRESSED,
                model=incident,
            )
            return WorkflowOutcome(
                machine_id=reading.machine_id,
                stage="DUPLICATE_SUPPRESSED",
                duplicate_suppressed=True,
                incident=incident,
                monitoring=monitoring,
            )

        try:
            # 3 & 4. Run the LCEL pipeline: Predictive Agent | Decision Agent.
            ctx = self._analysis_chain.invoke(
                _AnalysisContext(incident=incident, alert=alert)
            )
            incident = ctx.incident
            prediction = ctx.prediction
            decision = ctx.decision
            if prediction is None or decision is None:
                raise RuntimeError("Analysis pipeline did not produce prediction/decision")

            # Pause critical actions for explicit human approval.
            if decision.is_critical or decision.requires_human_approval:
                incident = self._set_status(incident, IncidentStatus.PENDING_APPROVAL)
                self._pending_decisions[incident.incident_id] = decision
                self._emit(
                    machine_id=reading.machine_id,
                    incident_id=incident.incident_id,
                    agent_name=AgentName.ORCHESTRATOR,
                    event_type=EventType.APPROVAL_REQUIRED,
                    model=decision,
                )
                return WorkflowOutcome(
                    machine_id=reading.machine_id,
                    stage=IncidentStatus.PENDING_APPROVAL.value,
                    incident=incident,
                    monitoring=monitoring,
                    prediction=prediction,
                    decision=decision,
                )

            # Auto-execute low/medium non-critical actions via Execution Runnable.
            incident = self._set_status(incident, IncidentStatus.EXECUTING)
            execution = self._execute_step.invoke(
                ExecutionRequest(
                    incident_id=incident.incident_id,
                    decision=decision,
                    approval=None,
                )
            )
            final_status = (
                IncidentStatus.RESOLVED if execution.executed else IncidentStatus.FAILED
            )
            incident = self._set_status(incident, final_status)
            self._emit(
                machine_id=reading.machine_id,
                incident_id=incident.incident_id,
                agent_name=AgentName.EXECUTION,
                event_type=(
                    EventType.ACTION_EXECUTED
                    if execution.executed
                    else EventType.ACTION_BLOCKED
                ),
                model=execution,
            )
            return WorkflowOutcome(
                machine_id=reading.machine_id,
                stage=final_status.value,
                incident=incident,
                monitoring=monitoring,
                prediction=prediction,
                decision=decision,
                execution=execution,
            )
        except Exception as exc:
            logger.exception(
                "Workflow failed for incident %s: %s", incident.incident_id, exc
            )
            incident = self._set_status(incident, IncidentStatus.FAILED)
            self._emit(
                machine_id=reading.machine_id,
                incident_id=incident.incident_id,
                agent_name=AgentName.ORCHESTRATOR,
                event_type=EventType.WORKFLOW_FAILED,
                model=incident,
            )
            return WorkflowOutcome(
                machine_id=reading.machine_id,
                stage=IncidentStatus.FAILED.value,
                incident=incident,
                monitoring=monitoring,
            )

    def submit_approval(self, approval: HumanApprovalDecision) -> WorkflowOutcome:
        """Resume a PENDING_APPROVAL incident with an explicit human decision."""
        incident = self._incidents.get_by_id(approval.incident_id)
        if incident is None:
            raise KeyError(f"Unknown incident_id '{approval.incident_id}'")
        if incident.status != IncidentStatus.PENDING_APPROVAL:
            raise ValueError(
                f"Incident '{incident.incident_id}' is in status "
                f"'{incident.status.value}', expected 'PENDING_APPROVAL'."
            )

        decision = self._recover_decision(incident.incident_id)
        request = ExecutionRequest(
            incident_id=incident.incident_id,
            decision=decision,
            approval=approval,
        )

        if not approval.approved:
            incident = (
                self._incidents.record_approval(
                    incident.incident_id, approval, IncidentStatus.REJECTED
                )
                or incident
            )
            self._emit(
                machine_id=incident.machine_id,
                incident_id=incident.incident_id,
                agent_name=AgentName.HUMAN,
                event_type=EventType.HUMAN_REJECTED,
                model=approval,
            )
            execution = self._execute_step.invoke(request)
            self._emit(
                machine_id=incident.machine_id,
                incident_id=incident.incident_id,
                agent_name=AgentName.EXECUTION,
                event_type=EventType.ACTION_BLOCKED,
                model=execution,
            )
            self._pending_decisions.pop(incident.incident_id, None)
            return WorkflowOutcome(
                machine_id=incident.machine_id,
                stage=IncidentStatus.REJECTED.value,
                incident=incident,
                decision=decision,
                execution=execution,
            )

        incident = (
            self._incidents.record_approval(
                incident.incident_id, approval, IncidentStatus.EXECUTING
            )
            or incident
        )
        self._emit(
            machine_id=incident.machine_id,
            incident_id=incident.incident_id,
            agent_name=AgentName.HUMAN,
            event_type=EventType.HUMAN_APPROVED,
            model=approval,
        )
        execution = self._execute_step.invoke(request)
        final_status = (
            IncidentStatus.RESOLVED if execution.executed else IncidentStatus.FAILED
        )
        incident = self._set_status(incident, final_status)
        self._emit(
            machine_id=incident.machine_id,
            incident_id=incident.incident_id,
            agent_name=AgentName.EXECUTION,
            event_type=(
                EventType.ACTION_EXECUTED
                if execution.executed
                else EventType.ACTION_BLOCKED
            ),
            model=execution,
        )
        self._pending_decisions.pop(incident.incident_id, None)
        return WorkflowOutcome(
            machine_id=incident.machine_id,
            stage=final_status.value,
            incident=incident,
            decision=decision,
            execution=execution,
        )

    def _run_predictive_step(self, ctx: _AnalysisContext) -> _AnalysisContext:
        """LCEL stage 1: run PredictiveAgent and log prediction/fallback events."""
        incident = self._set_status(ctx.incident, IncidentStatus.ANALYZING)
        prediction = self._predictive_step.invoke(
            PredictionRequest(incident_id=incident.incident_id, alert=ctx.alert)
        )
        if prediction.source == PredictionSource.DETERMINISTIC_FALLBACK:
            self._emit(
                machine_id=incident.machine_id,
                incident_id=incident.incident_id,
                agent_name=AgentName.PREDICTIVE,
                event_type=EventType.LLM_FALLBACK_USED,
                model=prediction,
            )
        self._emit(
            machine_id=incident.machine_id,
            incident_id=incident.incident_id,
            agent_name=AgentName.PREDICTIVE,
            event_type=EventType.PREDICTION_GENERATED,
            model=prediction,
        )
        return ctx.model_copy(update={"incident": incident, "prediction": prediction})

    def _run_decision_step(self, ctx: _AnalysisContext) -> _AnalysisContext:
        """LCEL stage 2: run DecisionAgent and log DECISION_PROPOSED event."""
        if ctx.prediction is None:
            raise ValueError("PredictionResult is required before DecisionAgent runs")
        incident = self._set_status(ctx.incident, IncidentStatus.DECIDING)
        decision = self._decision_step.invoke(
            DecisionRequest(alert=ctx.alert, prediction=ctx.prediction)
        )
        self._emit(
            machine_id=incident.machine_id,
            incident_id=incident.incident_id,
            agent_name=AgentName.DECISION,
            event_type=EventType.DECISION_PROPOSED,
            model=decision,
        )
        return ctx.model_copy(update={"incident": incident, "decision": decision})

    def _recover_decision(self, incident_id: str) -> DecisionProposal:
        """Fetch the cached DecisionProposal or re-validate from event history."""
        cached = self._pending_decisions.get(incident_id)
        if cached is not None:
            return cached

        for event in self._events.list_events(incident_id=incident_id, limit=50):
            if event.event_type == EventType.DECISION_PROPOSED:
                return DecisionProposal.model_validate(event.payload)

        raise ValueError(
            f"No DECISION_PROPOSED event found for incident '{incident_id}'."
        )

    def _set_status(
        self,
        incident: Incident,
        status: IncidentStatus,
    ) -> Incident:
        updated = self._incidents.update_status(incident.incident_id, status)
        return updated or incident.model_copy(update={"status": status})

    def _emit(
        self,
        *,
        machine_id: str,
        agent_name: AgentName,
        event_type: EventType,
        model: BaseModel | None = None,
        incident_id: str | None = None,
    ) -> None:
        event = WorkflowEvent.from_model(
            machine_id=machine_id,
            incident_id=incident_id,
            agent_name=agent_name,
            event_type=event_type,
            model=model,
        )
        self._events.append(event)
