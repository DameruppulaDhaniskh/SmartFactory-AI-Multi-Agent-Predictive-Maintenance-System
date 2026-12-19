# SmartFactory AI

**Agentic AI-Based Industrial Intelligence & Digital Twin System** *(Prototype)*

SmartFactory AI is an end-to-end smart factory monitoring prototype where four specialized AI agents collaborate to detect equipment anomalies, diagnose likely root causes using **NVIDIA Nemotron** (via LangChain LCEL), apply deterministic safety rules, and **pause for explicit human approval** before executing any critical action.

> **Transparency Note:** The 3D factory floor is an interactive **Three.js / React Three Fiber Digital Twin Prototype** — it does **not** use NVIDIA Omniverse, OpenUSD, or Isaac Sim in this build. See the [NVIDIA Technology Integration Mapping](#nvidia-technology-integration-mapping) below.

---

## Problem Statement

Industrial monitoring systems typically run into two pitfalls:
1. **Alert fatigue & wasted LLM cost:** Streaming every raw sensor tick to an LLM or opening a new ticket on every repeated reading is slow, expensive, and noisy.
2. **Unsafe autonomy:** Letting an LLM independently trigger equipment shutdowns or maintenance actions is unacceptable in safety-critical environments.

**SmartFactory AI solves both** by combining deterministic Python rules, active-incident deduplication, selective Nemotron reasoning, strict Pydantic data contracts, and a mandatory human-in-the-loop (HITL) execution gate.

---

## Features Implemented

- **4-Agent Orchestrated Pipeline** (`backend/app/orchestrator/workflow.py`)
  - **Monitoring Agent** (`agents/monitoring.py`): Deterministic threshold evaluation per machine; normal readings **never** call the LLM.
  - **Predictive Intelligence Agent** (`agents/predictive.py`): LangChain LCEL chain (`ChatPromptTemplate | ChatNVIDIA | PydanticOutputParser`) invoked *only* for new, deduplicated anomalies, with clean deterministic fallback if the API is unavailable.
  - **Decision-Making Agent** (`agents/decision.py`): Combines predictive context with deterministic safety rules (`rules/safety_rules.py`) — LLMs can never downgrade safety criticality.
  - **Execution Agent** (`agents/execution.py`): Auto-executes single-metric warnings and enforces a **hard code gate** refusing critical actions unless `HumanApprovalDecision(approved=True)` is explicitly provided.
- **Lightweight Incident Deduplication** (`services/dedup.py`): Keys active incidents on `(machine_id, anomaly_type)` (backed by MongoDB partial unique index `idx_incidents_active_dedup`), incrementing `occurrence_count` and suppressing redundant Nemotron calls.
- **Strict Pydantic Contracts** (`schemas/`): All agents exchange validated Pydantic models (`extra="forbid"`), not arbitrary dictionaries.
- **Full Auditability** (`schemas/events.py`): Append-only `WorkflowEvent` history tracking every agent and operator action (`READING_RECEIVED`, `NORMAL_CLEARED`, `ANOMALY_DETECTED`, `DUPLICATE_SUPPRESSED`, `LLM_FALLBACK_USED`, `PREDICTION_GENERATED`, `DECISION_PROPOSED`, `APPROVAL_REQUIRED`, `HUMAN_APPROVED`, `HUMAN_REJECTED`, `ACTION_EXECUTED`, `ACTION_BLOCKED`, `WORKFLOW_FAILED`).
- **MongoDB Persistence with Safe Fallback** (`db/mongo.py`, `db/repositories.py`, `main.py`): Stores readings, incidents, and workflow events in MongoDB (Atlas or local), falling back cleanly to in-memory storage if unreachable at startup.
- **FastAPI REST API & Live WebSockets** (`api/routes.py`, `api/websocket.py`, `services/ws_manager.py`): Live streaming of readings, incidents, and events over `/ws/stream` plus on-demand fault injection.
- **Dark-Theme Industrial Dashboard** (`frontend/src/`):
  - Interactive **Three.js / React Three Fiber** 3D factory floor (`CNC-01`, `PRESS-01`, `OVEN-01`, `CONV-01`) color-coded green/amber/red with pulsing beacons on critical/pending incidents.
  - Live **Recharts** Temperature and Vibration line charts with warning/critical threshold reference lines.
  - **Incidents & Human Approval** panel with **Approve** / **Reject** buttons, optional notes, and `Nemotron` vs. `Deterministic Fallback` provenance badge.
  - **Multi-Agent Workflow Timeline** defaulting to anomalies & decisions only (with toggle for routine ticks) plus cached incident insights.
- **Automated Offline Test Suite** (`backend/tests/`): 38 pytest tests across Stages 1–4 using mocks/in-memory fakes (no live API key or MongoDB required).

---

## Architecture Diagram

```mermaid
flowchart LR
    subgraph Frontend["Frontend (React + Vite :5173)"]
        UI["Dashboard (App.jsx)"]
        Twin["Three.js Digital Twin (FactoryScene.jsx)"]
        Charts["Recharts (TelemetryCharts.jsx)"]
        Panels["Incidents, ControlBar & EventTimeline"]
    end

    subgraph Backend["FastAPI Backend (:8000)"]
        REST["REST API (/api/*, /health)"]
        WS["WebSocket (/ws/stream)"]
        Sim["SensorSimulator (3s ticks + fault injection)"]
        Orch["WorkflowOrchestrator (workflow.py)"]
        Dedup["IncidentDeduplicator (dedup.py)"]

        subgraph Agents["4 Specialized AI Agents"]
            A1["1. MonitoringAgent (Rules)"]
            A2["2. PredictiveAgent (LCEL + Nemotron)"]
            A3["3. DecisionAgent (Safety Rules)"]
            A4["4. ExecutionAgent (HITL Gate)"]
        end
    end

    subgraph External["Persistence & AI"]
        Mongo[("MongoDB (or In-Memory fallback)")]
        Nemotron["NVIDIA Nemotron API (integrate.api.nvidia.com/v1)"]
    end

    UI <-->|"HTTP JSON"| REST
    WS -->|"Live reading / incident / event"| UI
    Sim -->|"SensorReading"| Orch
    REST -->|"Simulate fault / Approve"| Orch
    Orch --> A1
    Orch --> Dedup
    Orch --> A2
    A2 -->|"New anomalies only"| Nemotron
    Orch --> A3
    Orch --> A4
    Orch <--> Mongo
    REST <--> Mongo
    REST --> WS
```

---

## Workflow Diagram (Normal vs. Critical Path)

```mermaid
flowchart TD
    Start(["SensorReading received"]) --> Save["Save reading & emit READING_RECEIVED"]
    Save --> Mon["1. MonitoringAgent (safety_rules.evaluate_reading)"]
    Mon --> Breached{"Threshold breached?"}

    Breached -->|"No (Normal)"| Normal["Emit NORMAL_CLEARED -> return NORMAL (LLM SKIPPED)"]

    Breached -->|"Yes (AnomalyAlert)"| Dedup["IncidentDeduplicator: match (machine_id, anomaly_type)"]
    Dedup --> DupCheck{"Active incident exists?"}

    DupCheck -->|"Yes (Duplicate)"| Suppress["Increment occurrence_count, emit DUPLICATE_SUPPRESSED (LLM SKIPPED)"]

    DupCheck -->|"No (New Incident)"| Pred["2. PredictiveAgent: ChatPromptTemplate | ChatNVIDIA | PydanticOutputParser"]
    Pred --> LLMOK{"Valid Nemotron response?"}
    LLMOK -->|"No (missing key / timeout / invalid JSON)"| Fallback["Emit LLM_FALLBACK_USED (deterministic fallback)"]
    LLMOK -->|"Yes"| NemOK["PredictionResult (source = nemotron)"]
    Fallback --> PredDone["Emit PREDICTION_GENERATED"]
    NemOK --> PredDone

    PredDone --> Dec["3. DecisionAgent (safety_rules.classify_risk)"]
    Dec --> DecDone["Emit DECISION_PROPOSED"]
    DecDone --> Crit{"CRITICAL or COMBINED warning?"}

    Crit -->|"No (Single-metric WARNING)"| AutoExec["4. ExecutionAgent: execute inspection ticket"]
    AutoExec --> AutoDone["Status = RESOLVED, emit ACTION_EXECUTED"]

    Crit -->|"Yes (Safety-critical)"| Pause["Status = PENDING_APPROVAL, emit APPROVAL_REQUIRED (PAUSED)"]
    Pause --> Human{"Human Operator decision"}

    Human -->|"approved = False"| Rej["HUMAN_REJECTED -> ExecutionAgent blocks -> Status = REJECTED (ACTION_BLOCKED)"]
    Human -->|"approved = True"| App["HUMAN_APPROVED -> ExecutionAgent executes -> Status = RESOLVED (ACTION_EXECUTED)"]
```

---

## NVIDIA Technology Integration Mapping

| NVIDIA Technology | Status in This Prototype | Role / Future Production Evolution |
| :--- | :--- | :--- |
| **NVIDIA Nemotron** | **Implemented** | Called via LangChain `ChatNVIDIA` for root-cause and failure-probability analysis on new anomalies (`nvidia/nemotron-3.5-lightning-30b-a3b` verified live with `enable_thinking: False` for fast JSON responses). |
| **NVIDIA NIM** | **Hosted API Used / Self-Hosted Future** | Consumes NVIDIA's hosted OpenAI-compatible inference endpoint (`https://integrate.api.nvidia.com/v1`). Production deployments can swap `NEMOTRON_BASE_URL` to a self-hosted NIM microservice container with zero code changes. |
| **NVIDIA Embedding Models (RAG)** | **Conceptual / Future** | Not implemented in this prototype. Maintenance PDFs could be embedded (e.g., via `nvidia/nemotron-3.5-embed-1b` or `nvidia/nemotron-3.5-embed-8b`) into a vector database to ground Predictive/Decision outputs in real SOP manuals. |
| **NVIDIA NeMo** | **Conceptual / Future** | Not used in this prototype. Could be introduced in production for domain fine-tuning and enterprise guardrail policies (NeMo Guardrails). |
| **NVIDIA Omniverse** | **Conceptual / Future (Not Implemented)** | **This prototype uses Three.js / React Three Fiber**, not Omniverse. In production, the 3D factory floor would migrate to Omniverse for photorealistic collaborative digital twins. |
| **OpenUSD** | **Conceptual / Future (Not Implemented)** | Production asset pipelines would describe machines, sensors, and floor layouts using Universal Scene Description (OpenUSD) layers synchronized with live telemetry. |
| **NVIDIA Isaac Sim** | **Conceptual / Future (Not Implemented)** | Current telemetry is synthetically generated in Python (`backend/app/simulation/simulator.py`). Production validation could stream physics-accurate sensor data from Isaac Sim. |

---

## Configured Machines & Thresholds

Defined in `backend/app/core/machine_config.py`:

| Machine ID | Name | Type | Temp Warn / Crit (°C) | Vibration Warn / Crit (mm/s) |
| :--- | :--- | :--- | :---: | :---: |
| `CNC-01` | CNC Mill #1 | `cnc_mill` | `75.0` / `90.0` | `4.5` / `7.5` |
| `PRESS-01` | Hydraulic Press #1 | `hydraulic_press` | `65.0` / `80.0` | `6.0` / `10.0` |
| `OVEN-01` | Industrial Oven #1 | `industrial_oven` | `210.0` / `240.0` | `2.5` / `5.0` |
| `CONV-01` | Conveyor Motor #1 | `conveyor_motor` | `60.0` / `75.0` | `3.5` / `6.5` |

---

## API & WebSocket Endpoints

| Method / Protocol | Path | Purpose |
| :--- | :--- | :--- |
| `GET` | `/health` | Returns `status`, `app`, `storage_mode` (`mongodb` or `in_memory`), `ws_connections`, and `simulator_enabled`. |
| `GET` | `/api/machines` | Lists all 4 machines and their configured thresholds. |
| `GET` | `/api/readings` | Recent sensor readings (optional `machine_id`, `limit`). |
| `GET` | `/api/incidents` | Active and historical incidents (optional `status`, `machine_id`, `limit`). |
| `POST` | `/api/incidents/{incident_id}/approve` | Submits `{ approved, notes, decided_by }` to resume or reject a `PENDING_APPROVAL` incident (`404` unknown, `409` invalid state). |
| `GET` | `/api/events` | Append-only `WorkflowEvent` history (optional `machine_id`, `incident_id`, `limit`). |
| `POST` | `/api/simulate/fault` | Triggers `{ machine_id, fault, severity }` (`overheat`, `high_vibration`, `combined`, `none`) through the full orchestrator workflow. |
| `WS` | `/ws/stream` | Broadcasts live `connected`, `reading`, `incident`, and `event` JSON frames. |

---

## Setup & Run Instructions

### Prerequisites
- **Python 3.11+** (built & verified on Python 3.13.3)
- **Node.js 18+** & **npm** (built & verified on Node v22.15.0 / npm 11.14.1)
- *(Optional)* **MongoDB** (local instance or MongoDB Atlas URI) — falls back cleanly to in-memory storage if omitted.
- *(Optional)* **NVIDIA API Key** — falls back cleanly to deterministic rule-based predictions if omitted.

### 1. Environment Variables (`.env`)
Copy `.env.example` to `.env` in the repository root (**never commit `.env`** — it is excluded by `.gitignore`):

```powershell
Copy-Item .env.example .env
```

Edit `.env` locally with your own values (placeholder names shown below):

```env
APP_NAME=SmartFactory AI
APP_ENV=development
LOG_LEVEL=INFO

MONGO_URI=mongodb://localhost:27017
MONGO_DB_NAME=smartfactory_ai

NVIDIA_API_KEY=your_nvidia_api_key_here
NEMOTRON_BASE_URL=https://integrate.api.nvidia.com/v1
NEMOTRON_MODEL=nvidia/nemotron-3.5-lightning-30b-a3b
NEMOTRON_TIMEOUT_SECONDS=25
```

*(Optional env flags supported by code: `ENABLE_SIMULATOR=true`, `SIMULATOR_INTERVAL_SECONDS=3.0`, `VITE_API_BASE_URL=http://localhost:8000`, `VITE_WS_URL=ws://localhost:8000/ws/stream`.)*

### 2. Install Backend Dependencies
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
```

### 3. Install Frontend Dependencies & Verify Build
```powershell
cd frontend
npm install
npm run build
```

### 4. Start Both Servers (Two Terminals)

**Terminal 1 — FastAPI Backend (`http://localhost:8000`):**
```powershell
cd d:\projects\SmartFactory-AI\backend
..\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

**Terminal 2 — React + Vite Frontend (`http://localhost:5173`):**
```powershell
cd d:\projects\SmartFactory-AI\frontend
npm run dev
```

Open **`http://localhost:5173`** for the dashboard, **`http://localhost:8000/health`** for runtime status, and **`http://localhost:8000/docs`** for interactive OpenAPI docs.

---

## Running the Test Suite

All tests run offline using mocks/in-memory fakes (no API key or running MongoDB needed):

```powershell
cd d:\projects\SmartFactory-AI\backend
..\.venv\Scripts\python.exe -m pytest -v
```

- `tests/test_schemas_and_config.py` — 12 tests (config, machine thresholds, Pydantic invariants)
- `tests/test_stage2.py` — 11 tests (simulator, safety rules, dedup, Mongo indexes & repositories)
- `tests/test_stage3.py` — 10 tests (LLM skipping, dedup cost control, LCEL parser chain, HITL gate, restart recovery)
- `tests/test_stage4.py` — 5 tests (FastAPI REST endpoints, `404`/`409` handling, `/ws/stream` live broadcasts)

---

## Demoing the Fault-Injection Workflow

1. Open `http://localhost:5173` and confirm the header shows **Live Stream** (green).
2. In the **ControlBar**, select **`OVEN-01` · `High Temperature (Overheat)` · `CRITICAL`** and click **Inject Fault**.
   - `OVEN-01` turns red and pulses in the 3D view; the temperature chart spikes past the `240°C` critical threshold.
   - An incident pauses at **`PENDING_APPROVAL`** with root-cause analysis labeled **`Nemotron`** (or **`Deterministic Fallback`** if unconfigured).
3. Click **Inject Fault** a **second time** with the same machine and fault to demonstrate **deduplication**: the existing incident updates to `Occurrences: 2` and the timeline logs `DUPLICATE_SUPPRESSED` (no second LLM call).
4. Enter optional operator notes and click **Approve** (transitions to `RESOLVED` with `HUMAN_APPROVED` → `ACTION_EXECUTED`) or **Reject** on a new fault (`REJECTED` with `HUMAN_REJECTED` → `ACTION_BLOCKED`).

See [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md) for a timed 2–3 minute video script and [PROJECT_GUIDE.md](PROJECT_GUIDE.md) for a beginner-friendly, file-by-file walkthrough.
