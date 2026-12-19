# SmartFactory AI

**Multi-Agent Predictive Maintenance & Real-Time 3D Factory Monitoring System**

SmartFactory AI is a full-stack industrial monitoring system where four specialized AI agents collaborate to monitor factory equipment telemetry, detect threshold breaches, diagnose likely root causes with **NVIDIA Nemotron** (via LangChain LCEL), enforce deterministic safety rules, and require explicit human approval before executing critical maintenance actions.

---

## Key Features

- **4-Agent Orchestrated Pipeline** (`backend/app/orchestrator/workflow.py`)
  - **Monitoring Agent** (`agents/monitoring.py`): Evaluates incoming sensor readings against machine-specific limits using deterministic Python rules. Normal readings never invoke the LLM.
  - **Predictive Intelligence Agent** (`agents/predictive.py`): Runs a LangChain LCEL chain (`ChatPromptTemplate | ChatNVIDIA | PydanticOutputParser`) only for new, deduplicated anomalies, with an automatic deterministic fallback if the API is unavailable or times out.
  - **Decision-Making Agent** (`agents/decision.py`): Combines predictive output with deterministic safety rules (`rules/safety_rules.py`) to propose actions and risk levels. Safety-critical classification can never be downgraded by the LLM.
  - **Execution Agent** (`agents/execution.py`): Auto-executes low-risk inspection tickets and enforces a hard code gate blocking critical actions unless an explicit `approved=True` decision is supplied by a human operator.
- **Active-Incident Deduplication** (`services/dedup.py`): Keys active incidents on `(machine_id, anomaly_type)` (backed by a MongoDB partial unique index) to increment occurrence counts and suppress redundant LLM calls for ongoing anomalies.
- **Strict Pydantic Contracts** (`schemas/`): All agent-to-agent handoffs use validated Pydantic models with `extra="forbid"`.
- **Append-Only Audit Trail** (`schemas/events.py`): Every agent and operator action is logged as a `WorkflowEvent` and streamed live to the dashboard.
- **MongoDB Persistence with Safe Fallback** (`db/mongo.py`, `db/repositories.py`): Stores readings, incidents, and workflow events in MongoDB (local or Atlas), falling back gracefully to in-memory storage if MongoDB is unreachable.
- **Real-Time Web Dashboard** (`frontend/src/`):
  - Interactive **Three.js / React Three Fiber** 3D factory floor showing live machine states (green/amber/red with pulsing critical beacons).
  - Live **Recharts** temperature and vibration charts with warning and critical threshold reference lines.
  - **Incidents & Human Approval** panel with **Approve** / **Reject** controls, operator notes, and prediction provenance badges (`Nemotron` vs. `Deterministic Fallback`).
  - **Multi-Agent Workflow Timeline** with a filter toggle for routine ticks vs. anomalies and decisions.

---

## Architecture Diagram

```mermaid
flowchart LR
    subgraph Frontend["Frontend (React + Vite :5173)"]
        UI["Dashboard (App.jsx)"]
        Twin["3D Factory Floor (FactoryScene.jsx)"]
        Charts["Live Charts (TelemetryCharts.jsx)"]
        Panels["ControlBar, Incidents & Event Timeline"]
    end

    subgraph Backend["FastAPI Backend (:8000)"]
        REST["REST API (/api/*, /health)"]
        WS["WebSocket (/ws/stream)"]
        Sim["SensorSimulator"]
        Orch["WorkflowOrchestrator"]
        Dedup["IncidentDeduplicator"]

        subgraph Agents["4 Specialized Agents"]
            A1["1. MonitoringAgent (Rules)"]
            A2["2. PredictiveAgent (LCEL + Nemotron)"]
            A3["3. DecisionAgent (Safety Rules)"]
            A4["4. ExecutionAgent (Approval Gate)"]
        end
    end

    subgraph External["Persistence & LLM"]
        Mongo[("MongoDB")]
        Nemotron["NVIDIA Nemotron API"]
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

## Workflow Diagram

```mermaid
flowchart TD
    Start(["SensorReading received"]) --> Save["Save reading & emit READING_RECEIVED"]
    Save --> Mon["1. MonitoringAgent (evaluate_reading)"]
    Mon --> Breached{"Threshold breached?"}

    Breached -->|"No (Normal)"| Normal["Emit NORMAL_CLEARED -> return NORMAL (LLM skipped)"]

    Breached -->|"Yes (AnomalyAlert)"| Dedup["IncidentDeduplicator: (machine_id, anomaly_type)"]
    Dedup --> DupCheck{"Active incident exists?"}

    DupCheck -->|"Yes"| Suppress["Increment occurrence_count, emit DUPLICATE_SUPPRESSED (LLM skipped)"]

    DupCheck -->|"No"| Pred["2. PredictiveAgent: Prompt | ChatNVIDIA | PydanticOutputParser"]
    Pred --> LLMOK{"Valid response?"}
    LLMOK -->|"No"| Fallback["Emit LLM_FALLBACK_USED (deterministic fallback)"]
    LLMOK -->|"Yes"| NemOK["PredictionResult (source = nemotron)"]
    Fallback --> PredDone["Emit PREDICTION_GENERATED"]
    NemOK --> PredDone

    PredDone --> Dec["3. DecisionAgent (classify_risk)"]
    Dec --> DecDone["Emit DECISION_PROPOSED"]
    DecDone --> Crit{"CRITICAL or COMBINED warning?"}

    Crit -->|"No (Single-metric WARNING)"| AutoExec["4. ExecutionAgent: execute inspection ticket"]
    AutoExec --> AutoDone["Status = RESOLVED, emit ACTION_EXECUTED"]

    Crit -->|"Yes"| Pause["Status = PENDING_APPROVAL, emit APPROVAL_REQUIRED"]
    Pause --> Human{"Operator decision"}

    Human -->|"approved = False"| Rej["HUMAN_REJECTED -> ExecutionAgent blocks -> REJECTED"]
    Human -->|"approved = True"| App["HUMAN_APPROVED -> ExecutionAgent executes -> RESOLVED"]
```

---

## Tech Stack

| Layer | Technologies |
| :--- | :--- |
| **Backend** | Python 3.11+, FastAPI, Uvicorn, Pydantic v2, pydantic-settings, WebSockets |
| **AI & Orchestration** | LangChain (`langchain-core`, `langchain-nvidia-ai-endpoints`), NVIDIA Nemotron API |
| **Database** | MongoDB (`pymongo`) with partial unique index for active-incident deduplication |
| **Frontend** | React 18, Vite 6, Recharts, Three.js, React Three Fiber, Drei, lucide-react |
| **Testing** | pytest, FastAPI `TestClient` |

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

| Method / Protocol | Path | Description |
| :--- | :--- | :--- |
| `GET` | `/health` | Service status, `storage_mode` (`mongodb` or `in_memory`), active WebSocket count, simulator status |
| `GET` | `/api/machines` | List all configured machines and their thresholds |
| `GET` | `/api/readings` | Recent sensor readings (optional `machine_id`, `limit`) |
| `GET` | `/api/incidents` | Active and historical incidents (optional `status`, `machine_id`, `limit`) |
| `POST` | `/api/incidents/{incident_id}/approve` | Submit `{ approved, notes, decided_by }` to execute or reject a `PENDING_APPROVAL` incident |
| `GET` | `/api/events` | Append-only `WorkflowEvent` history (optional `machine_id`, `incident_id`, `limit`) |
| `POST` | `/api/simulate/fault` | Inject `{ machine_id, fault, severity }` (`overheat`, `high_vibration`, `combined`, `none`) |
| `WS` | `/ws/stream` | Streams live `connected`, `reading`, `incident`, and `event` JSON payloads |

---

## Repository Structure

```text
SmartFactory-AI/
├── .env.example
├── .gitignore
├── README.md
├── backend/
│   ├── requirements.txt
│   ├── app/
│   │   ├── main.py
│   │   ├── core/          # config.py, machine_config.py, logging.py
│   │   ├── schemas/       # telemetry.py, incidents.py, agents.py, events.py
│   │   ├── db/            # mongo.py, repositories.py
│   │   ├── simulation/    # simulator.py
│   │   ├── rules/         # safety_rules.py
│   │   ├── services/      # dedup.py, llm_client.py, ws_manager.py
│   │   ├── agents/        # monitoring.py, predictive.py, decision.py, execution.py
│   │   ├── orchestrator/  # workflow.py
│   │   └── api/           # routes.py, websocket.py
│   └── tests/             # pytest unit & integration tests
└── frontend/
    ├── package.json
    ├── vite.config.js
    ├── index.html
    └── src/
        ├── App.jsx
        ├── index.css
        ├── api/           # client.js
        ├── twin3d/        # FactoryScene.jsx
        ├── charts/        # TelemetryCharts.jsx
        └── components/    # ControlBar.jsx, IncidentsPanel.jsx, EventTimeline.jsx
```

---

## Getting Started

### Prerequisites
- Python 3.11+
- Node.js 18+ and npm
- *(Optional)* MongoDB (local or Atlas URI)
- *(Optional)* NVIDIA API key for live Nemotron reasoning (otherwise deterministic fallback is used)

### 1. Configure Environment
Copy `.env.example` to `.env` in the repository root and fill in your local values:

```powershell
Copy-Item .env.example .env
```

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

### 2. Install Dependencies
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt

cd frontend
npm install
npm run build
```

### 3. Run Backend & Frontend (Two Terminals)

**Terminal 1 — FastAPI Backend (`http://localhost:8000`):**
```powershell
cd backend
..\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

**Terminal 2 — React + Vite Frontend (`http://localhost:5173`):**
```powershell
cd frontend
npm run dev
```

Open `http://localhost:5173` for the dashboard, `http://localhost:8000/health` for service status, and `http://localhost:8000/docs` for interactive API docs.

---

## Running Tests

All unit and integration tests run offline with mocks and in-memory stores:

```powershell
cd backend
..\.venv\Scripts\python.exe -m pytest -v
```
