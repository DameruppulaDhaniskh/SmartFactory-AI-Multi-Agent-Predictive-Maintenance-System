# SmartFactory AI — Demo Video Script (2–3 Minutes)

A tight, rehearsed walkthrough for presenting **SmartFactory AI** in an internship review or recorded demo video. Keep both servers running before you hit record:

- **Backend:** `cd d:\projects\SmartFactory-AI\backend` → `..\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000`
- **Frontend:** `cd d:\projects\SmartFactory-AI\frontend` → `npm run dev`
- **Browser tab:** `http://localhost:5173` (refresh cleanly right before recording so the floor starts all green).

---

## Timed Script

### 0:00 – 0:25 | Architecture Overview & Opening
**Show on screen:**
- Full dashboard at `http://localhost:5173` (header badges visible: **4-Agent Pipeline + HITL Gate**, **MongoDB** / **In-Memory**, **Live Stream**).
- Briefly orbit the **3D Factory Floor** and point at the *"Three.js Digital Twin Prototype"* label.
- *(Optional)* Briefly show the Mermaid diagram in `README.md` or just gesture across the 4 dashboard panels.

**Say:**
> "Hi, this is **SmartFactory AI**, an agentic industrial intelligence prototype. Instead of dumping every sensor reading into an LLM or letting AI trigger unsafe shutdowns, it uses **4 specialized agents** orchestrated by FastAPI and LangChain: a deterministic **Monitoring Agent**, a **Predictive Agent** powered by **NVIDIA Nemotron**, a rule-constrained **Decision Agent**, and an **Execution Agent** with a hard human-approval gate. Everything persists to MongoDB and streams live over WebSockets to this React dashboard and **Three.js** digital twin prototype."

---

### 0:25 – 0:50 | Live Normal Readings Skipping the LLM
**Show on screen:**
- Click **`OVEN-01`** in the 3D scene (or tab) so the live **Temperature (°C)** and **Vibration (mm/s)** charts focus on `OVEN-01` (staying below the dashed yellow `210°C` warning and red `240°C` critical lines).
- In **Multi-Agent Workflow Timeline**, click **Show All Events** briefly so viewers see `READING_RECEIVED` → `NORMAL_CLEARED` (*"Within machine thresholds — skipped LLM call."*), then click **Hide Normal Ticks** so the timeline stays clean.

**Say:**
> "Every 3 seconds our simulator emits readings for four machines — here we're inspecting `OVEN-01`, with warning at 210°C and critical at 240°C. Right now readings are healthy. The Monitoring Agent evaluates them with deterministic Python rules and marks them `NORMAL_CLEARED` — **zero LLM calls** are spent on normal data."

---

### 0:50 – 1:25 | Inject a Critical Fault on `OVEN-01` & Nemotron Analysis
**Show on screen:**
- In the **ControlBar**, select **`OVEN-01 — Industrial Oven #1`**, **`High Temperature (Overheat)`**, **`CRITICAL`**.
- Click **Inject Fault**.
- Let viewers see:
  1. `OVEN-01` turns **red and pulses** in the 3D digital twin.
  2. The **Temperature** chart spikes above the red `240°C` dashed line.
  3. A new card appears in **Incidents & Human Approval** paused at **`PENDING_APPROVAL`**, showing the **`Nemotron`** badge *(or **`Deterministic Fallback`** if offline)*, `likely_cause`, failure probability, and recommended action.

**Say:**
> "Now let's inject a critical overheat fault on `OVEN-01`. Because this crosses the 240°C critical limit, the orchestrator passes it to the **Predictive Agent**, which calls **NVIDIA Nemotron** through a LangChain LCEL pipeline (`ChatPromptTemplate | ChatNVIDIA | PydanticOutputParser`). We get structured root-cause analysis and failure probability — and if the API ever times out, it falls back deterministically so the safety workflow never stalls. Next, the **Decision Agent** checks our safety rules and pauses the incident at `PENDING_APPROVAL`."

---

### 1:25 – 1:45 | Deduplication Proof (Quick Bonus Click)
**Show on screen:**
- Click **Inject Fault** a **second time** with the exact same `OVEN-01` + `Overheat` + `CRITICAL`.
- Point to **`Occurrences: 2`** on the *same* incident card and **`DUPLICATE_SUPPRESSED`** in the timeline.

**Say:**
> "If the machine keeps reporting the same ongoing overheat, our lightweight deduplication check — backed by a MongoDB partial unique index — updates `Occurrences` to 2 and logs `DUPLICATE_SUPPRESSED`. No duplicate ticket, and no second Nemotron API call."

---

### 1:45 – 2:15 | Human Approval, Execution & `WorkflowEvent` Timeline
**Show on screen:**
- Type a short note in the `OVEN-01` card (e.g., `"Thermal spike confirmed, approve controlled shutdown"`).
- Click **Approve**.
- Watch the card flip to **`RESOLVED`**, `OVEN-01` calm down, and read through the clean **Multi-Agent Workflow Timeline**:
  `ANOMALY_DETECTED` → `PREDICTION_GENERATED` → `DECISION_PROPOSED` → `APPROVAL_REQUIRED` → `DUPLICATE_SUPPRESSED` → `HUMAN_APPROVED` → `ACTION_EXECUTED`.

**Say:**
> "In code, our **Execution Agent** enforces a hard safety gate: it refuses to run any critical action without an explicit `approved=True` decision from a human. Once I approve, it records `HUMAN_APPROVED`, simulates the controlled thermal shutdown, logs `ACTION_EXECUTED`, and resolves the incident — leaving a complete, auditable event trail."

---

### 2:15 – 2:45 | Production Mapping & Wrap-Up
**Show on screen:**
- Smoothly orbit the 3D scene and hover/pan across all 4 machines.
- Optionally flash `README.md`'s **NVIDIA Technology Integration Mapping** table.

**Say:**
> "To be transparent about scope: today's 3D view is a **Three.js prototype** running on simulated Python telemetry, while **NVIDIA Nemotron** is live via NVIDIA's hosted API. In a production evolution, the exact same agent architecture and Pydantic contracts could connect to **self-hosted NIM** containers, **RAG** with NVIDIA embedding models over maintenance manuals, **Isaac Sim** for physics-accurate telemetry, and **Omniverse / OpenUSD** for the factory digital twin. Thank you!"

---

## Quick Recording Tips
- Use **1080p** and keep browser zoom at **90–100%** so the 3D scene, charts, incidents, and timeline all fit cleanly without constant scrolling.
- If you want to show the **Reject** path too (adds ~15s): inject `CNC-01` · `High Vibration` · `CRITICAL`, click **Reject**, and point to `REJECTED` + `ACTION_BLOCKED` in the timeline.
- Double-check your `.env` is **not** visible in any IDE tab on screen while recording!
