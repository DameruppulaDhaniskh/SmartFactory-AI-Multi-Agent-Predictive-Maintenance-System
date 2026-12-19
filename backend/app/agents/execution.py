"""Agent 4: Execution Agent.

Executes low-risk simulated maintenance actions directly and enforces a hard
defense-in-depth approval gate in code for any critical action: it refuses to
execute unless an explicit HumanApprovalDecision(approved=True) is supplied.
"""

from langchain_core.runnables import RunnableLambda

from app.schemas.agents import (
    ExecutionOutcome,
    ExecutionRequest,
    ExecutionResult,
)


class ExecutionAgent:
    """Simulated action executor with a mandatory human-approval code gate."""

    def execute(self, request: ExecutionRequest) -> ExecutionResult:
        """Execute a safe action or block/reject critical actions lacking approval."""
        decision = request.decision
        approval = request.approval
        needs_approval = decision.is_critical or decision.requires_human_approval

        # Hard safety gate: critical actions can NEVER execute without approved=True.
        if needs_approval:
            if approval is None:
                return ExecutionResult(
                    incident_id=request.incident_id,
                    action_taken="NONE",
                    executed=False,
                    outcome=ExecutionOutcome.BLOCKED_AWAITING_APPROVAL,
                    message=(
                        "Blocked critical action because no human approval decision "
                        "was provided."
                    ),
                )
            if approval.approved is not True:
                return ExecutionResult(
                    incident_id=request.incident_id,
                    action_taken="NONE",
                    executed=False,
                    outcome=ExecutionOutcome.REJECTED_BY_HUMAN,
                    message=(
                        f"Blocked critical action; rejected by {approval.decided_by}."
                    ),
                )

        # Honor explicit rejection even on non-critical actions if supplied.
        if approval is not None and approval.approved is False:
            return ExecutionResult(
                incident_id=request.incident_id,
                action_taken="NONE",
                executed=False,
                outcome=ExecutionOutcome.REJECTED_BY_HUMAN,
                message=f"Action cancelled; rejected by {approval.decided_by}.",
            )

        approver_note = (
            f" (approved by {approval.decided_by})"
            if approval is not None and approval.approved is True
            else " (auto-safe non-critical action)"
        )
        return ExecutionResult(
            incident_id=request.incident_id,
            action_taken=decision.recommended_action,
            executed=True,
            outcome=ExecutionOutcome.SIMULATED_SUCCESS,
            message=(
                f"Simulated execution completed: {decision.recommended_action}"
                f"{approver_note}."
            ),
        )

    def as_runnable(self) -> RunnableLambda[ExecutionRequest, ExecutionResult]:
        """Expose this gated executor as a LangChain RunnableLambda."""
        return RunnableLambda(self.execute, name="execution_agent")
