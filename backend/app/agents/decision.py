"""Agent 3: Decision-Making Agent.

Combines predictive insight with deterministic safety rules to propose a
corrective maintenance action. Safety-critical classification and the human
approval requirement are always dictated by deterministic rules, never the LLM.
"""

from langchain_core.runnables import RunnableLambda
from pydantic import BaseModel, ConfigDict

from app.rules.safety_rules import classify_risk
from app.schemas.agents import AnomalyAlert, DecisionProposal, PredictionResult
from app.schemas.incidents import AnomalyType, RiskLevel


class DecisionRequest(BaseModel):
    """Validated input model when invoking DecisionAgent as a Runnable."""

    model_config = ConfigDict(extra="forbid")

    alert: AnomalyAlert
    prediction: PredictionResult


class DecisionAgent:
    """Produces a validated DecisionProposal constrained by safety rules."""

    def propose(
        self,
        alert: AnomalyAlert,
        prediction: PredictionResult,
    ) -> DecisionProposal:
        """Combine alert, prediction, and safety rules into a proposed action."""
        risk_level, is_critical, requires_approval, rule_reason = classify_risk(alert)
        recommended_action = self._select_action(alert, prediction, risk_level)

        return DecisionProposal(
            incident_id=prediction.incident_id,
            recommended_action=recommended_action,
            risk_level=risk_level,
            is_critical=is_critical,
            requires_human_approval=requires_approval,
            rule_reason=rule_reason,
        )

    def as_runnable(self) -> RunnableLambda[DecisionRequest, DecisionProposal]:
        """Expose this deterministic decision step as a LangChain RunnableLambda."""
        return RunnableLambda(
            lambda req: self.propose(req.alert, req.prediction),
            name="decision_agent",
        )

    @staticmethod
    def _select_action(
        alert: AnomalyAlert,
        prediction: PredictionResult,
        risk_level: RiskLevel,
    ) -> str:
        if risk_level == RiskLevel.CRITICAL:
            actions = {
                AnomalyType.OVERHEAT: (
                    f"Controlled thermal shutdown of {alert.machine_id} and cooling inspection"
                ),
                AnomalyType.HIGH_VIBRATION: (
                    f"Emergency halt of {alert.machine_id} for bearing and mount inspection"
                ),
                AnomalyType.COMBINED: (
                    f"Immediate safe shutdown of {alert.machine_id} and full mechanical lockout"
                ),
            }
            return f"{actions[alert.anomaly_type]} (suspected: {prediction.likely_cause})"

        actions = {
            AnomalyType.OVERHEAT: (
                f"Create maintenance inspection ticket and monitor cooling on {alert.machine_id}"
            ),
            AnomalyType.HIGH_VIBRATION: (
                f"Create vibration inspection ticket and reduce load advisory for {alert.machine_id}"
            ),
            AnomalyType.COMBINED: (
                f"Create urgent multi-sensor inspection ticket for {alert.machine_id}"
            ),
        }
        return actions[alert.anomaly_type]
