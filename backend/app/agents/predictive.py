"""Agent 2: Predictive Intelligence Agent (LangChain LCEL pipeline).

Invoked only after an anomaly passes monitoring and deduplication. Composes
`ChatPromptTemplate | model | PydanticOutputParser(LLMPredictionPayload)` and
converts the parsed payload into our full `PredictionResult` schema. Uses
`PydanticOutputParser` instead of `with_structured_output()` to avoid NVIDIA's
unsupported `guided_json` request parameter on newer Nemotron endpoints.
"""

from typing import Any, Protocol

from langchain_core.output_parsers import PydanticOutputParser
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.runnables import Runnable, RunnableLambda
from pydantic import BaseModel, ConfigDict, Field

from app.core.logging import get_logger
from app.rules.safety_rules import build_fallback_prediction
from app.schemas.agents import AnomalyAlert, PredictionResult, PredictionSource
from app.services.llm_client import LLMPredictionPayload

logger = get_logger(__name__)

_OUTPUT_PARSER = PydanticOutputParser(pydantic_object=LLMPredictionPayload)

# Declarative prompt template embedding exact JSON schema rules via partial().
PREDICTIVE_PROMPT = ChatPromptTemplate.from_messages(
    [
        (
            "system",
            "You are an industrial predictive maintenance assistant. "
            "Analyze the machine anomaly and respond ONLY with a valid JSON object "
            "matching the schema below. Keep values concise and exact:\n"
            "- failure_probability must be a float between 0.0 and 1.0 (not text).\n"
            "- urgency must be strictly 'WARNING' or 'CRITICAL'.\n"
            "Do not include markdown commentary outside the JSON object.\n\n"
            "{format_instructions}",
        ),
        (
            "user",
            "Machine: {machine_id}\n"
            "Anomaly type: {anomaly_type}\n"
            "Severity: {severity}\n"
            "Breached metrics: {breached_metrics}\n"
            "Observed temperature (C): {observed_temperature_c} "
            "(warning={warning_threshold_temp_c}, critical={critical_threshold_temp_c})\n"
            "Observed vibration (mm/s): {observed_vibration_mm_s} "
            "(warning={warning_threshold_vibration_mm_s}, critical={critical_threshold_vibration_mm_s})",
        ),
    ]
).partial(format_instructions=_OUTPUT_PARSER.get_format_instructions())


class PredictionRequest(BaseModel):
    """Validated input model when invoking PredictiveAgent as a Runnable."""

    model_config = ConfigDict(extra="forbid")

    incident_id: str = Field(min_length=1)
    alert: AnomalyAlert


class ChatModelProvider(Protocol):
    """Minimal contract satisfied by NemotronClient and offline test fakes."""

    def get_model(self) -> Runnable[Any, Any] | None: ...


class PredictiveAgent:
    """Runs an LCEL prompt | model | parser pipeline with deterministic fallback."""

    def __init__(self, llm_client: ChatModelProvider) -> None:
        self._llm_client = llm_client

    def build_chain(self) -> Runnable[dict[str, Any], LLMPredictionPayload] | None:
        """Build the LCEL chain: ChatPromptTemplate | model | PydanticOutputParser."""
        model = self._llm_client.get_model()
        if model is None:
            return None
        return PREDICTIVE_PROMPT | model | _OUTPUT_PARSER

    def analyze(
        self,
        incident_id: str,
        alert: AnomalyAlert,
    ) -> PredictionResult:
        """Produce a validated PredictionResult for a new, deduplicated anomaly."""
        try:
            chain = self.build_chain()
            if chain is None:
                return build_fallback_prediction(incident_id, alert)

            payload = chain.invoke(self._to_prompt_variables(alert))
            if not isinstance(payload, LLMPredictionPayload):
                payload = LLMPredictionPayload.model_validate(payload)

            return PredictionResult(
                incident_id=incident_id,
                likely_cause=payload.likely_cause,
                failure_probability=payload.failure_probability,
                urgency=payload.urgency,
                reasoning_summary=payload.reasoning_summary,
                source=PredictionSource.NEMOTRON,
            )
        except Exception as exc:
            logger.warning(
                "Predictive LCEL chain failed for %s (%s); using deterministic fallback.",
                incident_id,
                exc,
            )
            return build_fallback_prediction(incident_id, alert)

    def as_runnable(self) -> RunnableLambda[PredictionRequest, PredictionResult]:
        """Expose this agent as a LangChain RunnableLambda."""
        return RunnableLambda(
            lambda req: self.analyze(req.incident_id, req.alert),
            name="predictive_agent",
        )

    @staticmethod
    def _to_prompt_variables(alert: AnomalyAlert) -> dict[str, Any]:
        return {
            "machine_id": alert.machine_id,
            "anomaly_type": alert.anomaly_type.value,
            "severity": alert.severity.value,
            "breached_metrics": ", ".join(alert.breached_metrics),
            "observed_temperature_c": alert.observed_temperature_c,
            "warning_threshold_temp_c": alert.warning_threshold_temp_c,
            "critical_threshold_temp_c": alert.critical_threshold_temp_c,
            "observed_vibration_mm_s": alert.observed_vibration_mm_s,
            "warning_threshold_vibration_mm_s": alert.warning_threshold_vibration_mm_s,
            "critical_threshold_vibration_mm_s": alert.critical_threshold_vibration_mm_s,
        }
