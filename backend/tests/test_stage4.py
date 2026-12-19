"""Stage 4 integration tests for FastAPI REST endpoints and WebSocket stream."""

from typing import Any

from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage
from langchain_core.runnables import Runnable, RunnableLambda

from app.core.config import Settings
from app.main import build_container, create_app
from app.schemas.events import EventType
from app.schemas.incidents import IncidentStatus


class FakeChatModelProvider:
    """Offline mock LangChain provider counting invocations."""

    def __init__(self) -> None:
        self.call_count = 0

    def get_model(self) -> Runnable[Any, Any]:
        def _respond(_prompt: Any) -> AIMessage:
            self.call_count += 1
            return AIMessage(
                content=(
                    '{"likely_cause": "Coolant circulation drop", '
                    '"failure_probability": 0.84, '
                    '"urgency": "CRITICAL", '
                    '"reasoning_summary": "API integration test prediction."}'
                )
            )

        return RunnableLambda(_respond, name="api_test_llm")


def _make_test_client() -> tuple[TestClient, FakeChatModelProvider]:
    llm = FakeChatModelProvider()
    settings = Settings(_env_file=None, nvidia_api_key=None)
    container = build_container(
        settings=settings,
        llm_client=llm,
        force_in_memory=True,
    )
    app = create_app(container=container, enable_simulator=False)
    return TestClient(app), llm


def test_health_and_list_machines() -> None:
    client, _ = _make_test_client()
    with client:
        health = client.get("/health")
        assert health.status_code == 200
        body = health.json()
        assert body["status"] == "ok"
        assert body["storage_mode"] == "in_memory"
        assert body["simulator_enabled"] is False

        machines = client.get("/api/machines")
        assert machines.status_code == 200
        machine_list = machines.json()
        assert len(machine_list) == 4
        ids = {m["machine_id"] for m in machine_list}
        assert {"CNC-01", "PRESS-01", "OVEN-01", "CONV-01"} == ids


def test_simulate_fault_dedup_approve_and_conflict() -> None:
    client, llm = _make_test_client()
    with client:
        # 1. Trigger a critical overheat fault on CNC-01.
        sim_resp = client.post(
            "/api/simulate/fault",
            json={
                "machine_id": "CNC-01",
                "fault": "overheat",
                "severity": "CRITICAL",
            },
        )
        assert sim_resp.status_code == 200
        paused = sim_resp.json()
        assert paused["stage"] == IncidentStatus.PENDING_APPROVAL.value
        assert paused["decision"]["requires_human_approval"] is True
        assert paused["execution"] is None
        incident_id = paused["incident"]["incident_id"]
        assert llm.call_count == 1

        # 2. Repeat same fault -> deduplicated, LLM not called a second time.
        dup_resp = client.post(
            "/api/simulate/fault",
            json={
                "machine_id": "CNC-01",
                "fault": "overheat",
                "severity": "CRITICAL",
            },
        )
        assert dup_resp.status_code == 200
        assert dup_resp.json()["duplicate_suppressed"] is True
        assert llm.call_count == 1

        # 3. Approve the incident -> executes action and marks RESOLVED.
        approve_resp = client.post(
            f"/api/incidents/{incident_id}/approve",
            json={
                "approved": True,
                "notes": "Verified sensor spike, execute safe stop.",
                "decided_by": "floor-supervisor",
            },
        )
        assert approve_resp.status_code == 200
        resolved = approve_resp.json()
        assert resolved["stage"] == IncidentStatus.RESOLVED.value
        assert resolved["execution"]["executed"] is True
        assert resolved["incident"]["status"] == IncidentStatus.RESOLVED.value

        # 4. Re-approving a resolved incident returns 409 Conflict.
        conflict_resp = client.post(
            f"/api/incidents/{incident_id}/approve",
            json={"approved": True, "notes": "Duplicate approval click"},
        )
        assert conflict_resp.status_code == 409

        # 5. Verify workflow events, readings, and incident filters.
        events_resp = client.get(
            "/api/events", params={"incident_id": incident_id, "limit": 50}
        )
        assert events_resp.status_code == 200
        event_types = {ev["event_type"] for ev in events_resp.json()}
        assert EventType.ANOMALY_DETECTED.value in event_types
        assert EventType.DUPLICATE_SUPPRESSED.value in event_types
        assert EventType.APPROVAL_REQUIRED.value in event_types
        assert EventType.HUMAN_APPROVED.value in event_types
        assert EventType.ACTION_EXECUTED.value in event_types

        readings_resp = client.get("/api/readings", params={"machine_id": "CNC-01"})
        assert readings_resp.status_code == 200
        assert len(readings_resp.json()) == 2

        resolved_list = client.get(
            "/api/incidents", params={"status": IncidentStatus.RESOLVED.value}
        )
        assert resolved_list.status_code == 200
        assert len(resolved_list.json()) == 1


def test_simulate_fault_and_reject_incident() -> None:
    client, _ = _make_test_client()
    with client:
        sim_resp = client.post(
            "/api/simulate/fault",
            json={
                "machine_id": "OVEN-01",
                "fault": "high_vibration",
                "severity": "CRITICAL",
            },
        )
        assert sim_resp.status_code == 200
        incident_id = sim_resp.json()["incident"]["incident_id"]

        reject_resp = client.post(
            f"/api/incidents/{incident_id}/approve",
            json={"approved": False, "notes": "False alarm during calibration."},
        )
        assert reject_resp.status_code == 200
        outcome = reject_resp.json()
        assert outcome["stage"] == IncidentStatus.REJECTED.value
        assert outcome["execution"]["executed"] is False
        assert outcome["incident"]["status"] == IncidentStatus.REJECTED.value

        events_resp = client.get("/api/events", params={"incident_id": incident_id})
        event_types = {ev["event_type"] for ev in events_resp.json()}
        assert EventType.HUMAN_REJECTED.value in event_types
        assert EventType.ACTION_BLOCKED.value in event_types


def test_unknown_machine_and_incident_return_404() -> None:
    client, _ = _make_test_client()
    with client:
        bad_machine = client.post(
            "/api/simulate/fault",
            json={"machine_id": "NO-SUCH-MACHINE", "fault": "overheat"},
        )
        assert bad_machine.status_code == 404

        bad_incident = client.post(
            "/api/incidents/does-not-exist/approve",
            json={"approved": True},
        )
        assert bad_incident.status_code == 404


def test_websocket_stream_receives_live_fault_and_approval_updates() -> None:
    client, _ = _make_test_client()
    with client:
        with client.websocket_connect("/ws/stream") as ws:
            handshake = ws.receive_json()
            assert handshake["type"] == "connected"

            sim_resp = client.post(
                "/api/simulate/fault",
                json={
                    "machine_id": "PRESS-01",
                    "fault": "combined",
                    "severity": "CRITICAL",
                },
            )
            assert sim_resp.status_code == 200
            incident_id = sim_resp.json()["incident"]["incident_id"]

            received_types: list[str] = []
            # Expect reading + incident + 5 workflow events (7 messages total).
            for _ in range(7):
                msg = ws.receive_json()
                received_types.append(msg["type"])

            assert "reading" in received_types
            assert "incident" in received_types
            assert "event" in received_types

            approve_resp = client.post(
                f"/api/incidents/{incident_id}/approve",
                json={"approved": True, "notes": "Approve via live demo"},
            )
            assert approve_resp.status_code == 200

            follow_up_types: list[str] = []
            # Expect updated incident + HUMAN_APPROVED + ACTION_EXECUTED.
            for _ in range(3):
                msg = ws.receive_json()
                follow_up_types.append(msg["type"])

            assert follow_up_types[0] == "incident"
            assert follow_up_types.count("event") == 2
