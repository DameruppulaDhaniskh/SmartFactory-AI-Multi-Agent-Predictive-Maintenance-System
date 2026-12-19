import { useCallback, useEffect, useMemo, useState } from 'react';
import { Cpu, Database, Wifi, WifiOff, X } from 'lucide-react';
import {
  approveIncident,
  checkHealth,
  fetchEvents,
  fetchIncidents,
  fetchMachines,
  fetchReadings,
  simulateFault,
  useFactoryStream,
} from './api/client.js';
import TelemetryCharts from './charts/TelemetryCharts.jsx';
import ControlBar from './components/ControlBar.jsx';
import EventTimeline from './components/EventTimeline.jsx';
import IncidentsPanel from './components/IncidentsPanel.jsx';
import FactoryScene from './twin3d/FactoryScene.jsx';

const ACTIVE_STATUSES = new Set([
  'DETECTED',
  'ANALYZING',
  'DECIDING',
  'PENDING_APPROVAL',
  'EXECUTING',
]);

function groupReadingsByMachine(readings) {
  const grouped = {};
  // API returns newest-first; reverse so charts plot chronologically left -> right.
  for (const reading of [...readings].reverse()) {
    const list = grouped[reading.machine_id] || [];
    list.push(reading);
    grouped[reading.machine_id] = list.slice(-40);
  }
  return grouped;
}

function sortIncidents(list) {
  return [...list].sort((a, b) => {
    const aPending = a.status === 'PENDING_APPROVAL' ? 1 : 0;
    const bPending = b.status === 'PENDING_APPROVAL' ? 1 : 0;
    if (aPending !== bPending) return bPending - aPending;
    return new Date(b.last_seen_at).getTime() - new Date(a.last_seen_at).getTime();
  });
}

function mergeInsightsFromEvents(prevMap, eventList) {
  let next = prevMap;
  for (const event of eventList) {
    if (!event.incident_id) continue;
    if (
      event.event_type !== 'PREDICTION_GENERATED' &&
      event.event_type !== 'DECISION_PROPOSED'
    ) {
      continue;
    }
    const existing = next[event.incident_id] || {};
    if (event.event_type === 'PREDICTION_GENERATED' && !existing.prediction) {
      if (next === prevMap) next = { ...prevMap };
      next[event.incident_id] = { ...existing, prediction: event.payload };
    } else if (event.event_type === 'DECISION_PROPOSED' && !existing.decision) {
      if (next === prevMap) next = { ...prevMap };
      next[event.incident_id] = { ...existing, decision: event.payload };
    }
  }
  return next;
}

export default function App() {
  const [machines, setMachines] = useState([]);
  const [readingsByMachine, setReadingsByMachine] = useState({});
  const [incidents, setIncidents] = useState([]);
  const [events, setEvents] = useState([]);
  const [incidentInsights, setIncidentInsights] = useState({});
  const [selectedMachineId, setSelectedMachineId] = useState(null);
  const [storageMode, setStorageMode] = useState(null);
  const [error, setError] = useState(null);
  const [isInjecting, setIsInjecting] = useState(false);
  const [busyIncidentId, setBusyIncidentId] = useState(null);

  const loadSnapshot = useCallback(async () => {
    try {
      setError(null);
      const [healthData, machineData, readingData, incidentData, eventData] =
        await Promise.all([
          checkHealth().catch(() => null),
          fetchMachines(),
          fetchReadings(null, 160),
          fetchIncidents(null, 50),
          fetchEvents(null, 200),
        ]);

      if (healthData?.storage_mode) {
        setStorageMode(healthData.storage_mode);
      }
      setMachines(machineData);
      setReadingsByMachine(groupReadingsByMachine(readingData));
      setIncidents(sortIncidents(incidentData));
      setEvents(eventData);
      setIncidentInsights((prev) => mergeInsightsFromEvents(prev, eventData));
      setSelectedMachineId((prev) =>
        prev && machineData.some((m) => m.machine_id === prev)
          ? prev
          : machineData[0]?.machine_id || null
      );
    } catch (err) {
      setError(
        `Unable to reach backend at http://localhost:8000 (${err.message}). Make sure FastAPI is running.`
      );
    }
  }, []);

  useEffect(() => {
    loadSnapshot();
  }, [loadSnapshot]);

  const handleStreamMessage = useCallback((msg) => {
    if (!msg?.type || !msg?.data) return;

    if (msg.type === 'reading') {
      const reading = msg.data;
      setReadingsByMachine((prev) => {
        const current = prev[reading.machine_id] || [];
        const updated = [...current, reading].slice(-40);
        return { ...prev, [reading.machine_id]: updated };
      });
      return;
    }

    if (msg.type === 'incident') {
      const incoming = msg.data;
      setIncidents((prev) => {
        const others = prev.filter((item) => item.incident_id !== incoming.incident_id);
        return sortIncidents([incoming, ...others]);
      });
      return;
    }

    if (msg.type === 'event') {
      const incoming = msg.data;
      setIncidentInsights((prev) => mergeInsightsFromEvents(prev, [incoming]));
      setEvents((prev) => {
        if (prev.some((ev) => ev.event_id === incoming.event_id)) return prev;
        return [incoming, ...prev].slice(0, 200);
      });
    }
  }, []);

  const wsState = useFactoryStream(handleStreamMessage);

  const handleInjectFault = async ({ machineId, fault, severity }) => {
    try {
      setIsInjecting(true);
      setError(null);
      setSelectedMachineId(machineId);
      const outcome = await simulateFault({ machineId, fault, severity });
      if (outcome?.incident) {
        const incId = outcome.incident.incident_id;
        setIncidents((prev) => {
          const others = prev.filter((item) => item.incident_id !== incId);
          return sortIncidents([outcome.incident, ...others]);
        });
        if (outcome.prediction || outcome.decision) {
          setIncidentInsights((prev) => ({
            ...prev,
            [incId]: {
              prediction: outcome.prediction || prev[incId]?.prediction,
              decision: outcome.decision || prev[incId]?.decision,
            },
          }));
        }
      }
      // Refresh events to keep timeline consistent even if WS reconnects.
      const latestEvents = await fetchEvents(null, 200);
      setEvents(latestEvents);
      setIncidentInsights((prev) => mergeInsightsFromEvents(prev, latestEvents));
    } catch (err) {
      setError(`Failed to inject fault: ${err.message}`);
    } finally {
      setIsInjecting(false);
    }
  };

  const handleApprove = async (incidentId, approved, notes) => {
    try {
      setBusyIncidentId(incidentId);
      setError(null);
      const outcome = await approveIncident(incidentId, {
        approved,
        notes,
        decidedBy: 'operator',
      });
      if (outcome?.incident) {
        const incId = outcome.incident.incident_id;
        setIncidents((prev) => {
          const others = prev.filter((item) => item.incident_id !== incId);
          return sortIncidents([outcome.incident, ...others]);
        });
        if (outcome.decision) {
          setIncidentInsights((prev) => ({
            ...prev,
            [incId]: {
              prediction: prev[incId]?.prediction,
              decision: outcome.decision,
            },
          }));
        }
      }
      const latestEvents = await fetchEvents(null, 200);
      setEvents(latestEvents);
      setIncidentInsights((prev) => mergeInsightsFromEvents(prev, latestEvents));
    } catch (err) {
      setError(`Approval action failed: ${err.message}`);
    } finally {
      setBusyIncidentId(null);
    }
  };

  const latestByMachine = useMemo(() => {
    const map = {};
    for (const machine of machines) {
      const list = readingsByMachine[machine.machine_id] || [];
      map[machine.machine_id] = list[list.length - 1] || null;
    }
    return map;
  }, [machines, readingsByMachine]);

  const activeIncidentByMachine = useMemo(() => {
    const map = {};
    for (const incident of incidents) {
      if (!ACTIVE_STATUSES.has(incident.status)) continue;
      const existing = map[incident.machine_id];
      if (!existing || incident.status === 'PENDING_APPROVAL') {
        map[incident.machine_id] = incident;
      }
    }
    return map;
  }, [incidents]);

  const selectedMachine =
    machines.find((m) => m.machine_id === selectedMachineId) || machines[0] || null;
  const selectedReadings = selectedMachine
    ? readingsByMachine[selectedMachine.machine_id] || []
    : [];
  const selectedLatest = selectedMachine
    ? latestByMachine[selectedMachine.machine_id] || null
    : null;

  const wsBadgeClass =
    wsState === 'live'
      ? 'badge badge-live'
      : wsState === 'connecting'
        ? 'badge badge-connecting'
        : 'badge badge-offline';

  return (
    <div className="app-shell">
      <header className="app-header">
        <div className="brand-group">
          <div className="brand-icon">
            <Cpu size={20} />
          </div>
          <div>
            <h1 className="brand-title">SmartFactory AI</h1>
            <p className="brand-subtitle">
              Agentic Industrial Intelligence · Three.js Digital Twin Prototype
            </p>
          </div>
        </div>

        <div className="header-badges">
          <span className="badge badge-cyan">4-Agent Pipeline + HITL Gate</span>
          {storageMode && (
            <span className="badge">
              <Database size={12} />
              {storageMode === 'mongodb' ? 'MongoDB' : 'In-Memory'}
            </span>
          )}
          <span className={wsBadgeClass}>
            {wsState === 'live' ? (
              <>
                <span className="pulse-dot" />
                <Wifi size={12} />
                Live Stream
              </>
            ) : wsState === 'connecting' ? (
              <>
                <Wifi size={12} />
                Connecting...
              </>
            ) : (
              <>
                <WifiOff size={12} />
                Reconnecting
              </>
            )}
          </span>
        </div>
      </header>

      {error && (
        <div className="error-banner" role="alert">
          <span>{error}</span>
          <button
            type="button"
            className="btn btn-ghost"
            style={{ padding: '4px 6px' }}
            onClick={() => setError(null)}
            aria-label="Dismiss error"
          >
            <X size={14} />
          </button>
        </div>
      )}

      <ControlBar
        machines={machines}
        selectedMachine={selectedMachine}
        latestReading={selectedLatest}
        onInjectFault={handleInjectFault}
        onRefresh={loadSnapshot}
        isInjecting={isInjecting}
      />

      <main className="dashboard-grid">
        <FactoryScene
          machines={machines}
          latestByMachine={latestByMachine}
          activeIncidentByMachine={activeIncidentByMachine}
          selectedMachineId={selectedMachine?.machine_id || null}
          onSelectMachine={setSelectedMachineId}
        />

        <TelemetryCharts
          machines={machines}
          selectedMachine={selectedMachine}
          readings={selectedReadings}
          onSelectMachine={setSelectedMachineId}
        />

        <IncidentsPanel
          incidents={incidents}
          incidentInsights={incidentInsights}
          onApprove={handleApprove}
          busyIncidentId={busyIncidentId}
        />

        <EventTimeline events={events} />
      </main>
    </div>
  );
}
