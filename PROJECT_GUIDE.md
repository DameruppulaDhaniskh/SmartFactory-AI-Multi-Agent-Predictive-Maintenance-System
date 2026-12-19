# SmartFactory AI — Project Guide

> A plain-English walkthrough of the **SmartFactory AI** codebase for learning, internship reviews, and live demos. Every file path, endpoint, threshold, model name, and environment variable below matches the actual repository.

---

## 1. Project Overview (Plain English)

### What SmartFactory AI Does
SmartFactory AI is an interactive **smart factory monitoring and maintenance prototype**. It simulates 4 factory machines streaming temperature, vibration, and RPM readings every 3 seconds, detects abnormal conditions automatically, asks an AI model (**NVIDIA Nemotron**) to diagnose *new* faults, proposes a maintenance action, and **pauses for a human operator's approval** before executing anything safety-critical.

Everything is displayed live in a dark-theme dashboard with:
- A **3D digital twin** built with Three.js / React Three Fiber (explicitly a prototype, *not* NVIDIA Omniverse).
- Real-time **Temperature & Vibration charts** with warning/critical threshold lines.
- An **Incidents & Human Approval** panel with **Approve** and **Reject** buttons.
- A live **Multi-Agent Workflow Timeline** showing every agent's activity.

### The Problem It Solves
Traditional industrial dashboards either:
1. **Spam humans with raw alerts** every few seconds for the same overheating machine, or
2. **Send every single sensor reading to an LLM**, which is slow, expensive, and unsafe for critical equipment.

SmartFactory AI solves both with a **hybrid architecture**:
- **Deterministic Python rules** handle fast threshold checks, safety-critical classification, and the hard human-approval gate.
- **Incident deduplication** ensures an ongoing fault only calls the LLM **once**, not on every repeated reading.
- **Generative AI (Nemotron via LangChain)** is used *only* where reasoning adds value: explaining probable root cause and failure risk for a brand-new anomaly.

### A Simple Real-World Analogy
Think of SmartFactory AI like a **factory control room team**:
1. **Monitoring Agent = Floor Sensor Guard**: Watches gauges every second. If readings look normal, says *"All good"* and never wakes up the specialist.
2. **Deduplication Check = Front Desk Receptionist**: If a guard reports *"CNC-01 is overheating"* and there is *already* an open ticket for CNC-01 overheating, the receptionist just puts a tally mark on the existing ticket instead of calling the specialist again.
3. **Predictive Agent = Senior Diagnostics Specialist (Nemotron)**: Only called for a *new* problem. Looks at the sensor readings and explains the likely cause and failure probability.
4. **Decision Agent = Safety Officer**: Reads the specialist's report **and** checks the factory safety rulebook. If a rule says *"this is critical,"* the officer stamps **"HUMAN APPROVAL REQUIRED"** — the AI cannot override the rulebook.
5. **Execution Agent = Machine Operator with a Safety Key**: Can auto-handle minor inspection tickets, **but physically refuses** to execute any critical shutdown unless a human manager turns the key (`approved=True`).
6. **Orchestrator = Control Room Manager**: Passes official forms (validated Pydantic models) between everyone, writes down every step in a logbook (`WorkflowEvent`), saves records to MongoDB, and broadcasts updates to the TV screens (WebSockets).

---

## 2. Complete Technology Stack Mapping

### Technologies Actually Used in This Codebase

| Technology | Role in SmartFactory AI | Where It Lives in the Code |
| :--- | :--- | :--- |
| **Python 3.13** | Backend runtime for rules, simulation, agents, and API | `backend/` |
| **FastAPI** | Serves REST endpoints, `/health`, CORS for Vite, startup/shutdown lifespan hooks, and background simulator loop | `backend/app/main.py`, `backend/app/api/routes.py` |
| **Uvicorn** | ASGI web server running FastAPI locally on port `8000` | Started via `uvicorn app.main:app --reload --port 8000` |
| **Pydantic & pydantic-settings** | Validates `.env` settings (`SecretStr` for API keys) and enforces strict typed contracts (`extra="forbid"`) between all 4 agents, DB, and API | `backend/app/core/config.py`, `backend/app/schemas/*.py` |
| **MongoDB (`pymongo`)** | Stores `readings`, `incidents` (with partial unique index for active deduplication), and append-only `workflow_events`. Falls back gracefully to in-memory stores if unreachable at startup | `backend/app/db/mongo.py`, `backend/app/db/repositories.py`, `backend/app/main.py` |
| **LangChain (`langchain-core` + `langchain-nvidia-ai-endpoints`)** | Composes the Predictive Agent as an LCEL chain (`ChatPromptTemplate \| model \| PydanticOutputParser`) and wraps deterministic agents as lightweight `RunnableLambda` steps | `backend/app/services/llm_client.py`, `backend/app/agents/*.py`, `backend/app/orchestrator/workflow.py` |
| **NVIDIA Nemotron API** | LLM reasoning model invoked **only** for new, deduplicated anomalies to estimate `likely_cause`, `failure_probability`, `urgency`, and `reasoning_summary` | `backend/app/services/llm_client.py`, `backend/app/agents/predictive.py` |
| **WebSockets** | Streams live `reading`, `incident`, and `event` JSON messages from backend to all connected browsers in real time | `backend/app/services/ws_manager.py`, `backend/app/api/websocket.py`, `frontend/src/api/client.js` |
| **React 18** | Interactive single-page dashboard managing state, REST hydration, WebSocket updates, and cached incident insights | `frontend/src/App.jsx`, `frontend/src/components/*.jsx` |
| **Vite 6** | Fast frontend dev server (`http://localhost:5173`) and production bundler (`npm run build`) | `frontend/vite.config.js`, `frontend/package.json` |
| **Recharts 2** | Live line charts for Temperature (°C) and Vibration (mm/s) with horizontal warning/critical threshold reference lines | `frontend/src/charts/TelemetryCharts.jsx` |
| **Three.js / React Three Fiber / Drei** | Interactive 3D digital twin showing 4 stylized machines color-coded green/amber/red with pulsing critical beacons and clickable floating labels | `frontend/src/twin3d/FactoryScene.jsx` |
| **lucide-react** | Crisp UI icons (status badges, lightning bolt, shield, approve/reject, filter) | `frontend/src/App.jsx`, `frontend/src/components/*.jsx` |
| **pytest (+ FastAPI TestClient)** | Automated unit and integration tests running completely offline using mocks/in-memory fakes | `backend/tests/test_schemas_and_config.py`, `test_stage2.py`, `test_stage3.py`, `test_stage4.py` |

*(No unnecessary bloat: `backend/requirements.txt` contains only 8 packages, and `frontend/package.json` contains only 7 runtime dependencies.)*

### Broader NVIDIA Ecosystem Mapping (Implemented vs. Future)

Be transparent about this in your internship review — reviewers love honesty about what is *built* versus *planned*:

| NVIDIA Technology | Status in This Project | Explanation |
| :--- | :--- | :--- |
| **NVIDIA Nemotron (Cloud API)** | **Implemented** | Called via `ChatNVIDIA` against `https://integrate.api.nvidia.com/v1` (verified live with `nvidia/nemotron-3.5-lightning-30b-a3b`). |
| **NVIDIA NIM** | **Hosted API used / Self-hosted Future** | We consume NVIDIA's hosted OpenAI-compatible NIM-style API endpoint (`integrate.api.nvidia.com/v1`). Self-hosting a local NIM container is a future deployment option. |
| **NVIDIA Embeddings & RAG** | **Future / Optional** | Not implemented yet. Your NVIDIA endpoint already exposes embedding models (`nvidia/nemotron-3.5-embed-1b`, `nvidia/nemotron-3.5-embed-8b`) that could index PDF maintenance manuals into a vector DB later. |
| **NVIDIA NeMo** | **Conceptual / Future** | Not used in this prototype. Would apply if fine-tuning custom models or deploying NeMo Guardrails at enterprise scale. |
| **NVIDIA Omniverse / OpenUSD** | **Not Implemented (Conceptual Future)** | Our 3D digital twin uses **Three.js / React Three Fiber** primitives and is explicitly labeled *"Three.js Digital Twin Prototype."* Omniverse/OpenUSD would be an enterprise upgrade. |
| **NVIDIA Isaac Sim** | **Not Implemented (Conceptual Future)** | Currently, sensor telemetry is generated synthetically in Python (`backend/app/simulation/simulator.py`), not physics-simulated in Isaac Sim. |

---

## 3. Architecture & Workflow Diagrams

### A. High-Level System Architecture

```mermaid
flowchart LR
    subgraph Frontend["Frontend (React + Vite :5173)"]
        UI["Dashboard UI (App.jsx)"]
        Twin["3D Twin (FactoryScene.jsx)"]
        Charts["Charts (TelemetryCharts.jsx)"]
        Panels["Incidents & Event Timeline"]
    end

    subgraph Backend["FastAPI Backend (:8000)"]
        REST["REST API (/api/*, /health)"]
        WS["WebSocket (/ws/stream)"]
        Sim["Sensor Simulator (every 3s + fault button)"]
        Orch["WorkflowOrchestrator (workflow.py)"]
        Dedup["IncidentDeduplicator (dedup.py)"]

        subgraph Agents["4 Specialized Agents"]
            A1["1. Monitoring (Rules)"]
            A2["2. Predictive (LCEL + Nemotron)"]
            A3["3. Decision (Safety Rules)"]
            A4["4. Execution (Approval Gate)"]
        end
    end

    subgraph External["Persistence & AI"]
        Mongo[("MongoDB Atlas / Local (or In-Memory fallback)")]
        NV["NVIDIA Nemotron API (integrate.api.nvidia.com/v1)"]
    end

    UI <-->|"HTTP JSON"| REST
    WS -->|"Live reading / incident / event"| UI
    Sim -->|"SensorReading"| Orch
    REST -->|"Simulate fault / Approve"| Orch
    Orch --> A1
    Orch --> Dedup
    Orch --> A2
    A2 -->|"Only for NEW anomalies"| NV
    Orch --> A3
    Orch --> A4
    Orch <--> Mongo
    REST <--> Mongo
    REST --> WS
```

### B. Normal Reading Path vs. Critical Fault Path

```mermaid
flowchart TD
    Start(["SensorReading enters process_reading()"]) --> Save["Save reading & emit READING_RECEIVED"]
    Save --> Mon["1. MonitoringAgent (safety_rules.evaluate_reading)"]
    Mon --> Check{"Threshold breached?"}

    Check -->|"No (Normal)"| Normal["Emit NORMAL_CLEARED & return NORMAL (LLM SKIPPED)"]

    Check -->|"Yes (AnomalyAlert)"| Dedup["IncidentDeduplicator: match (machine_id, anomaly_type) in active incidents"]
    Dedup --> IsDup{"Active incident already exists?"}

    IsDup -->|"Yes (Duplicate)"| Suppress["Increment occurrence_count, upgrade severity if needed, emit DUPLICATE_SUPPRESSED (LLM SKIPPED)"]

    IsDup -->|"No (New Incident)"| Pred["2. PredictiveAgent: LCEL (Prompt | ChatNVIDIA | PydanticOutputParser)"]
    Pred --> PredFail{"API missing / timeout / bad JSON?"}
    PredFail -->|"Yes"| Fallback["Emit LLM_FALLBACK_USED (build_fallback_prediction)"]
    PredFail -->|"No"| NemOK["source = nemotron"]
    Fallback --> PredDone["Emit PREDICTION_GENERATED"]
    NemOK --> PredDone

    PredDone --> Dec["3. DecisionAgent (safety_rules.classify_risk)"]
    Dec --> DecDone["Emit DECISION_PROPOSED"]
    DecDone --> Crit{"is_critical OR requires_human_approval?"}

    Crit -->|"No (Single-metric WARNING)"| AutoExec["4. ExecutionAgent: execute auto-safe ticket"]
    AutoExec --> AutoRes["Status = RESOLVED, emit ACTION_EXECUTED"]

    Crit -->|"Yes (CRITICAL or COMBINED)"| Pause["Status = PENDING_APPROVAL, emit APPROVAL_REQUIRED (PAUSED)"]
    Pause --> Human{"Human Operator clicks Approve or Reject"}

    Human -->|"approved = False"| Rej["Record HUMAN_REJECTED -> ExecutionAgent blocks -> Status = REJECTED (ACTION_BLOCKED)"]
    Human -->|"approved = True"| App["Record HUMAN_APPROVED -> ExecutionAgent executes -> Status = RESOLVED (ACTION_EXECUTED)"]
```

---

## 4. The 4 AI Agents Explained

Every agent lives in its own module under `backend/app/agents/`, exchanges **validated Pydantic models** (never raw dictionaries), and exposes `.as_runnable()` so it composes cleanly with LangChain Runnables.

| Agent | Single Responsibility | Rules vs. LLM (and Why) | Input Pydantic Model | Output Pydantic Model |
| :--- | :--- | :--- | :--- | :--- |
| **1. Monitoring Agent**<br>`agents/monitoring.py` | Compare incoming telemetry against that machine's warning/critical limits and emit an alert only on breach. | **Deterministic Python rules only** (`safety_rules.evaluate_reading`). Fast, exact, free, and prevents normal readings from hitting the LLM. | `SensorReading` | `MonitoringResult` (contains optional `AnomalyAlert`) |
| **2. Predictive Intelligence Agent**<br>`agents/predictive.py` | Diagnose *new, deduplicated* anomalies: probable root cause, failure probability (`0.0–1.0`), urgency, and reasoning summary. | **LLM via LangChain LCEL** (`ChatNVIDIA` + `PydanticOutputParser`), with **deterministic fallback** if the API is unavailable. Free-form reasoning helps operators understand *why* a fault matters. | `PredictionRequest` (`incident_id`, `alert: AnomalyAlert`) | `PredictionResult` (`source`: `"nemotron"` or `"deterministic_fallback"`) |
| **3. Decision-Making Agent**<br>`agents/decision.py` | Recommend a maintenance action and assign risk level + human-approval requirement. | **Deterministic Python rules govern criticality** (`safety_rules.classify_risk`). The LLM's `likely_cause` enriches the text description, **never** decides whether human approval is required. | `DecisionRequest` (`alert`, `prediction`) | `DecisionProposal` (enforces invariant: critical ⇒ `requires_human_approval=True`) |
| **4. Execution Agent**<br>`agents/execution.py` | Execute low-risk simulated actions directly, and enforce a **hard code gate** on critical actions. | **Deterministic Python only** — zero LLM involvement. Even if called directly outside the orchestrator, it refuses critical actions unless `approval is not None and approval.approved is True`. | `ExecutionRequest` (`incident_id`, `decision`, optional `approval: HumanApprovalDecision`) | `ExecutionResult` (`executed`, `outcome`, `action_taken`, `message`) |

### Configured Machine Thresholds (`backend/app/core/machine_config.py`)

| Machine ID | Name | Type | Temp Warn / Crit (°C) | Vibration Warn / Crit (mm/s) |
| :--- | :--- | :--- | :---: | :---: |
| `CNC-01` | CNC Mill #1 | `cnc_mill` | `75.0` / `90.0` | `4.5` / `7.5` |
| `PRESS-01` | Hydraulic Press #1 | `hydraulic_press` | `65.0` / `80.0` | `6.0` / `10.0` |
| `OVEN-01` | Industrial Oven #1 | `industrial_oven` | `210.0` / `240.0` | `2.5` / `5.0` |
| `CONV-01` | Conveyor Motor #1 | `conveyor_motor` | `60.0` / `75.0` | `3.5` / `6.5` |

> **Safety Rule Highlight (`safety_rules.py`):** A single-metric `WARNING` is classified as `MEDIUM` risk (safe for an automated inspection ticket). **Any** `CRITICAL` breach — or a `COMBINED` warning where *both* temperature and vibration breach simultaneously — is automatically classified as `CRITICAL` and requires human approval.

---

## 5. Where & How the LLM Calls Work

Here is the exact step-by-step call trace whenever a **new** fault arrives:

1. **`backend/app/orchestrator/workflow.py` (`WorkflowOrchestrator.process_reading`)**
   - Saves the `SensorReading`, emits `READING_RECEIVED`, and runs `self._monitor_step.invoke(reading)`.
   - If normal → emits `NORMAL_CLEARED` and **stops immediately** (0 LLM calls).
2. **`backend/app/services/dedup.py` (`IncidentDeduplicator.process_alert`)**
   - Looks up an active incident matching `(machine_id, anomaly_type)` across `ACTIVE_INCIDENT_STATUSES` (`DETECTED`, `ANALYZING`, `DECIDING`, `PENDING_APPROVAL`, `EXECUTING`).
   - Backed in MongoDB by a **partial unique index** (`idx_incidents_active_dedup`).
   - If found → increments `occurrence_count`, upgrades severity (`WARNING` → `CRITICAL`, never downgrades), emits `DUPLICATE_SUPPRESSED`, and **stops immediately** (0 additional LLM calls).
   - If not found → creates a new `Incident` and proceeds to the LCEL analysis pipeline:
     ```python
     self._analysis_chain = (
         RunnableLambda(self._run_predictive_step, name="predictive_stage")
         | RunnableLambda(self._run_decision_step, name="decision_stage")
     )
     ```
3. **`backend/app/agents/predictive.py` (`PredictiveAgent.analyze`)**
   - Builds the LangChain LCEL chain:
     ```python
     chain = PREDICTIVE_PROMPT | model | _OUTPUT_PARSER
     ```
   - `PREDICTIVE_PROMPT` (`ChatPromptTemplate`) injects machine metrics, thresholds, and exact JSON schema instructions via `.partial(format_instructions=...)`.
   - `_OUTPUT_PARSER` is `PydanticOutputParser(pydantic_object=LLMPredictionPayload)`. Using `PydanticOutputParser` instead of `with_structured_output()` avoids an unsupported `guided_json` field rejected by newer NVIDIA endpoints (`HTTP 400`).
   - `LLMPredictionPayload` contains **only** the 4 fields the LLM should produce (`likely_cause`, `failure_probability`, `urgency`, `reasoning_summary`). Python stamps `incident_id`, `generated_at`, and `source=PredictionSource.NEMOTRON` itself so the LLM can never invent IDs or spoof provenance.
4. **`backend/app/services/llm_client.py` (`NemotronClient.get_model`)**
   - Initializes `ChatNVIDIA` **lazily** (because `ChatNVIDIA.__init__()` probes `/v1/models` immediately over the network).
   - Reads config from `backend/app/core/config.py`: `NVIDIA_API_KEY`, `NEMOTRON_BASE_URL`, `NEMOTRON_MODEL`, and `NEMOTRON_TIMEOUT_SECONDS`.
   - Sets `max_completion_tokens=1024` and `model_kwargs={"chat_template_kwargs": {"enable_thinking": False}}` so reasoning models like `nvidia/nemotron-3.5-lightning-30b-a3b` reply with crisp JSON in ~1–2 seconds (warm) instead of exhausting tokens on hidden thinking traces.
5. **Deterministic Fallback (Guaranteed Reliability)**
   - If `NVIDIA_API_KEY` is missing/placeholder, `ChatNVIDIA` fails to initialize, the request times out, or the returned JSON fails Pydantic validation:
     - `PredictiveAgent` logs a warning and calls `safety_rules.build_fallback_prediction(...)`.
     - Returns `PredictionResult(source=PredictionSource.DETERMINISTIC_FALLBACK)`.
     - The orchestrator emits `LLM_FALLBACK_USED` so the dashboard transparently marks the card as **Deterministic Fallback** instead of **Nemotron**.
   - **Key takeaway for interviews:** The safety workflow *never* stalls or crashes just because the LLM is unavailable.

---

## 6. File-by-File Quick Reference

### Backend (`backend/app/`)

| File | What It Does |
| :--- | :--- |
| `main.py` | FastAPI entry point. Configures logging, CORS (`http://localhost:5173`, `http://127.0.0.1:5173`), lifespan hooks (MongoDB connect + index creation with in-memory fallback), optional background simulator loop, `/health`, and mounts REST + WS routers. |
| `core/config.py` | `Settings(BaseSettings)` loading `.env` from repo root. Holds `APP_NAME`, `APP_ENV`, `LOG_LEVEL`, `MONGO_URI`, `MONGO_DB_NAME`, `NVIDIA_API_KEY` (`SecretStr`), `NEMOTRON_BASE_URL`, `NEMOTRON_MODEL`, and `NEMOTRON_TIMEOUT_SECONDS`. |
| `core/machine_config.py` | Machine-specific temperature and vibration thresholds for `CNC-01`, `PRESS-01`, `OVEN-01`, and `CONV-01`, plus read-only lookup helpers. |
| `core/logging.py` | Standard-library logging formatter (`configure_logging`, `get_logger`) with duplicate-handler guard. |
| `schemas/telemetry.py` | `MachineStatus`, `MachineThresholds` (frozen, enforces `critical > warning`), and `SensorReading`. |
| `schemas/incidents.py` | `AnomalyType`, `Severity`, `RiskLevel`, `IncidentStatus`, `ACTIVE_INCIDENT_STATUSES`, `HumanApprovalDecision`, and `Incident` (with `is_active` and `dedup_key`). |
| `schemas/agents.py` | Strict inter-agent contracts: `AnomalyAlert`, `MonitoringResult`, `PredictionSource`, `PredictionResult`, `DecisionProposal` (enforces critical ⇒ approval), `ExecutionOutcome`, `ExecutionRequest`, `ExecutionResult`. |
| `schemas/events.py` | `AgentName`, `EventType`, and `WorkflowEvent` with `from_model(...)` helper that serializes a validated Pydantic model for MongoDB/WebSocket audit logging. |
| `db/mongo.py` | PyMongo client setup (`tz_aware=True`, 5s timeout), collection constants (`readings`, `incidents`, `workflow_events`), `ping_database`, and `ensure_indexes` (incl. `idx_incidents_active_dedup`). |
| `db/repositories.py` | `ReadingRepository`, `IncidentRepository`, and `WorkflowEventRepository`. Converts enums to strings while preserving BSON datetimes, and strips `_id` before Pydantic re-validation. |
| `simulation/simulator.py` | `FaultMode` (`none`, `overheat`, `high_vibration`, `combined`) and `SensorSimulator` emitting normal baselines or targeted faults. |
| `rules/safety_rules.py` | Pure deterministic Python: `evaluate_reading`, `classify_risk`, `is_safety_critical`, and `build_fallback_prediction`. Zero LLM calls. |
| `services/dedup.py` | `IncidentDeduplicator` preventing duplicate active incidents for `(machine_id, anomaly_type)` and handling concurrent `DuplicateKeyError` cleanly. |
| `services/llm_client.py` | `LLMPredictionPayload` and lazy `NemotronClient` wrapping LangChain `ChatNVIDIA`. |
| `services/ws_manager.py` | `ConnectionManager` tracking active WebSockets and broadcasting `reading`, `incident`, and `event` JSON messages (dropping disconnected sockets cleanly). |
| `agents/monitoring.py` | Agent 1 (`MonitoringAgent`): deterministic threshold evaluation + `.as_runnable()`. |
| `agents/predictive.py` | Agent 2 (`PredictiveAgent`): LangChain LCEL (`PREDICTIVE_PROMPT \| model \| _OUTPUT_PARSER`) + fallback + `.as_runnable()`. |
| `agents/decision.py` | Agent 3 (`DecisionAgent`): deterministic risk rules + action proposal + `.as_runnable()`. |
| `agents/execution.py` | Agent 4 (`ExecutionAgent`): auto-safe execution + hard `approved=True` code gate + `.as_runnable()`. |
| `orchestrator/workflow.py` | `WorkflowOrchestrator`: owns state transitions, dedup gate, LCEL analysis chain, event logging, HITL pause/resume, and restart-safe `DecisionProposal` recovery from `DECISION_PROPOSED` events. |
| `api/routes.py` | REST endpoints: `GET /api/machines`, `GET /api/readings`, `GET /api/incidents`, `GET /api/events`, `POST /api/incidents/{incident_id}/approve`, `POST /api/simulate/fault`. |
| `api/websocket.py` | WebSocket endpoint `/ws/stream` sending `connected` handshake and streaming live updates. |

### Backend Tests (`backend/tests/`)

| File | What It Tests |
| :--- | :--- |
| `test_schemas_and_config.py` | Settings defaults, logging idempotency, machine thresholds, and Pydantic invariants (12 tests). |
| `test_stage2.py` | Simulator ranges, safety rule boundaries, fallback predictions, deduplication, partial unique index, and repository round-trips (11 tests). |
| `test_stage3.py` | Normal readings skip LLM, duplicates skip repeated LLM calls, hard approval gate, end-to-end approve/reject/warning paths, restart recovery, and mocked LCEL parser tests (10 tests). |
| `test_stage4.py` | FastAPI `TestClient` integration tests for `/health`, `/api/machines`, `/api/simulate/fault`, `/api/incidents/{id}/approve`, `404`/`409` handling, and `/ws/stream` WebSocket broadcasts (5 tests). |

### Frontend (`frontend/src/`)

| File | What It Does |
| :--- | :--- |
| `main.jsx` | Mounts `<App />` into `index.html` and imports global styles. |
| `index.css` | Dark industrial theme, responsive grid layout, status badges, pulse animations, and panel styling. |
| `api/client.js` | Thin REST wrapper (`checkHealth`, `fetchMachines`, `fetchReadings`, `fetchIncidents`, `fetchEvents`, `approveIncident`, `simulateFault`) + `useFactoryStream` reconnecting WebSocket hook. |
| `App.jsx` | Hydrates state via REST, applies live WebSocket updates, **caches `incidentInsights`** so resolved cards keep their root-cause and action boxes, and composes the dashboard layout. |
| `twin3d/FactoryScene.jsx` | React Three Fiber 3D scene with distinct stylized shapes for each `machine_type`, OrbitControls, green/amber/red status coding with pulsing critical beacons, clickable `<Html>` labels, and *"Three.js Digital Twin Prototype"* label. |
| `charts/TelemetryCharts.jsx` | Recharts Temperature & Vibration line charts for the selected machine with horizontal warning (yellow) and critical (red) `<ReferenceLine>`s. |
| `components/ControlBar.jsx` | **Inject Fault** form (machine, fault type, severity) calling `POST /api/simulate/fault`, refresh button, and selected machine KPI strip. |
| `components/IncidentsPanel.jsx` | Lists active/paused and historical incidents with root cause, source badge (`Nemotron` vs `Deterministic Fallback`), recommended action, occurrence counter, notes input, and **Approve** / **Reject** buttons. |
| `components/EventTimeline.jsx` | Live feed of `WorkflowEvent` entries showing timestamp, agent name, event type, machine ID, and summary — hides routine `READING_RECEIVED` / `NORMAL_CLEARED` ticks by default with a **Show All Events** toggle. |

### Environment Variables

| Variable | Where Defined | Default / Notes |
| :--- | :--- | :--- |
| `APP_NAME` | `config.py` / `.env.example` | `SmartFactory AI` |
| `APP_ENV` | `config.py` / `.env.example` | `development` |
| `LOG_LEVEL` | `config.py` / `.env.example` | `INFO` |
| `MONGO_URI` | `config.py` / `.env.example` | `mongodb://localhost:27017` (or your MongoDB Atlas `mongodb+srv://...` URI) |
| `MONGO_DB_NAME` | `config.py` / `.env.example` | `smartfactory_ai` |
| `NVIDIA_API_KEY` | `config.py` / `.env.example` | Secret key (`nvapi-...`), wrapped in `SecretStr` (never logged or committed) |
| `NEMOTRON_BASE_URL` | `config.py` / `.env.example` | `https://integrate.api.nvidia.com/v1` |
| `NEMOTRON_MODEL` | `config.py` / `.env.example` | Default in code is `nvidia/llama-3.1-nemotron-70b-instruct`; set `nvidia/nemotron-3.5-lightning-30b-a3b` in `.env` (verified working on your account) |
| `NEMOTRON_TIMEOUT_SECONDS` | `config.py` / `.env.example` | `12` (recommend `20`–`25` for live cloud demos) |
| `ENABLE_SIMULATOR` | `main.py` (optional env) | `true` (emits normal readings every tick) |
| `SIMULATOR_INTERVAL_SECONDS` | `main.py` (optional env) | `3.0` |
| `VITE_API_BASE_URL` | `frontend/src/api/client.js` (optional) | `http://localhost:8000` |
| `VITE_WS_URL` | `frontend/src/api/client.js` (optional) | `ws://localhost:8000/ws/stream` |

---

## 7. How the Live Demo Works

### Step-by-Step Run Instructions

**Terminal 1 — Backend (`http://localhost:8000`):**
```powershell
cd d:\projects\SmartFactory-AI\backend
..\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

**Terminal 2 — Frontend (`http://localhost:5173`):**
```powershell
cd d:\projects\SmartFactory-AI\frontend
npm run dev
```

*(Quick backend check URLs: `http://localhost:8000/health` and `http://localhost:8000/docs`.)*

### Optional Offline Test Check
```powershell
cd d:\projects\SmartFactory-AI\backend
..\.venv\Scripts\python.exe -m pytest -v
```

### 2–3 Minute Demo Video Checklist (What to Show & Say)

1. **0:00–0:30 — Overview & Normal Operations**
   - Show the full dashboard at `http://localhost:5173`.
   - Point out the green **Live Stream** badge, **MongoDB** (or **In-Memory**) badge, and *"Three.js Digital Twin Prototype"* label (be upfront it's Three.js, not Omniverse).
   - Briefly toggle **Show All Events** on the timeline to show `NORMAL_CLEARED` (*"skipped LLM call"*), then toggle it back off.
   - *Say:* *"Normal telemetry is evaluated by deterministic Python rules in the Monitoring Agent — we never waste LLM calls on healthy readings."*

2. **0:30–1:10 — Inject a Critical Fault**
   - Select **`CNC-01` · `High Temperature (Overheat)` · `CRITICAL`** and click **Inject Fault**.
   - Show `CNC-01` turning **red and pulsing** in 3D, the temperature chart crossing the red dashed line (`90°C`), and the incident card pausing at **`PENDING_APPROVAL`** with root cause (**Nemotron** badge, or **Deterministic Fallback** if offline) and recommended action.
   - *Say:* *"Now the orchestrator invoked Nemotron via LangChain LCEL (`Prompt | ChatNVIDIA | PydanticOutputParser`), got structured root-cause analysis, and the Decision Agent's safety rules paused the workflow for mandatory human approval."*

3. **1:10–1:35 — Prove Deduplication**
   - Click **Inject Fault** a **second time** with the exact same machine and fault.
   - Point at **`Occurrences: 2`** on the *same* incident card and **`DUPLICATE_SUPPRESSED`** in the timeline.
   - *Say:* *"Because an active incident already exists for `(CNC-01, OVERHEAT)`, our deduplication layer incremented the counter and skipped a second Nemotron API call."*

4. **1:35–2:15 — Human-in-the-Loop Approve & Reject**
   - Type a short note (e.g., *"Verified on floor camera"*) and click **Approve** → status flips to **`RESOLVED`**, timeline shows `HUMAN_APPROVED` → `ACTION_EXECUTED`.
   - *(Optional quick bonus)* Inject **`OVEN-01` · `High Vibration` · `CRITICAL`** and click **Reject** → status flips to **`REJECTED`**, timeline shows `HUMAN_REJECTED` → `ACTION_BLOCKED`.
   - *Say:* *"Even if an LLM suggests a shutdown, our Execution Agent enforces a hard code gate: no critical action can execute without an explicit `approved=True` decision from a human."*

5. **2:15–2:40 — Wrap-Up & Architecture Value**
   - Show the **3D camera orbit** clicking between machines to update the charts.
   - *Say:* *"Everything exchanges strict Pydantic schemas, persists to MongoDB with a partial unique index for dedup, and falls back deterministically if the LLM API is unavailable. Next steps would be RAG over maintenance manuals using NVIDIA embeddings and eventually upgrading the 3D view toward OpenUSD/Omniverse."*
