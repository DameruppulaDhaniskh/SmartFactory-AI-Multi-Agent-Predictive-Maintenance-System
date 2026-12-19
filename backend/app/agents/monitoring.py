"""Agent 1: Monitoring Agent.

Evaluates each SensorReading using deterministic machine thresholds so normal
readings are filtered out early and never sent to the LLM.
"""

from langchain_core.runnables import RunnableLambda

from app.rules.safety_rules import evaluate_reading
from app.schemas.agents import MonitoringResult
from app.schemas.telemetry import SensorReading


class MonitoringAgent:
    """Deterministic telemetry monitor producing validated MonitoringResult models."""

    def analyze(self, reading: SensorReading) -> MonitoringResult:
        """Evaluate a sensor reading and raise an AnomalyAlert only on breach."""
        alert = evaluate_reading(reading)
        return MonitoringResult(
            reading=reading,
            is_anomaly=alert is not None,
            alert=alert,
        )

    def as_runnable(self) -> RunnableLambda[SensorReading, MonitoringResult]:
        """Expose this deterministic monitor as a LangChain RunnableLambda."""
        return RunnableLambda(self.analyze, name="monitoring_agent")
