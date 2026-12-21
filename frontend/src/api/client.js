import { useEffect, useRef, useState } from 'react';

const API_BASE = (import.meta.env.VITE_API_URL || 'http://localhost:8000').replace(
  /\/+$/,
  ''
);
const WS_URL = import.meta.env.VITE_WS_URL || 'ws://localhost:8000/ws/stream';

async function requestJson(path, options = {}) {
  const response = await fetch(`${API_BASE}${path}`, {
    headers: {
      'Content-Type': 'application/json',
      ...(options.headers || {}),
    },
    ...options,
  });

  if (!response.ok) {
    let detail = `HTTP ${response.status}`;
    try {
      const errBody = await response.json();
      if (errBody?.detail) {
        detail = String(errBody.detail);
      }
    } catch {
      // Leave default HTTP status message.
    }
    throw new Error(detail);
  }

  return response.json();
}

export function checkHealth() {
  return requestJson('/health');
}

export function fetchMachines() {
  return requestJson('/api/machines');
}

export function fetchReadings(machineId, limit = 120) {
  const params = new URLSearchParams({ limit: String(limit) });
  if (machineId) {
    params.set('machine_id', machineId);
  }
  return requestJson(`/api/readings?${params.toString()}`);
}

export function fetchIncidents(status, limit = 50) {
  const params = new URLSearchParams({ limit: String(limit) });
  if (status) {
    params.set('status', status);
  }
  return requestJson(`/api/incidents?${params.toString()}`);
}

export function fetchEvents(machineId, limit = 120) {
  const params = new URLSearchParams({ limit: String(limit) });
  if (machineId) {
    params.set('machine_id', machineId);
  }
  return requestJson(`/api/events?${params.toString()}`);
}

export function approveIncident(incidentId, { approved, notes = '', decidedBy = 'operator' }) {
  return requestJson(`/api/incidents/${encodeURIComponent(incidentId)}/approve`, {
    method: 'POST',
    body: JSON.stringify({
      approved,
      notes,
      decided_by: decidedBy,
    }),
  });
}

export function simulateFault({ machineId, fault = 'overheat', severity = 'CRITICAL' }) {
  return requestJson('/api/simulate/fault', {
    method: 'POST',
    body: JSON.stringify({
      machine_id: machineId,
      fault,
      severity,
    }),
  });
}

/**
 * Connects to ws://localhost:8000/ws/stream with simple automatic reconnect.
 * Returns current connection state: 'connecting' | 'live' | 'disconnected'.
 */
export function useFactoryStream(onMessage) {
  const [connectionState, setConnectionState] = useState('connecting');
  const onMessageRef = useRef(onMessage);
  onMessageRef.current = onMessage;

  useEffect(() => {
    let active = true;
    let socket = null;
    let reconnectTimer = null;

    const connect = () => {
      if (!active) return;
      setConnectionState('connecting');

      socket = new WebSocket(WS_URL);

      socket.onopen = () => {
        if (active) setConnectionState('live');
      };

      socket.onmessage = (event) => {
        try {
          const parsed = JSON.parse(event.data);
          onMessageRef.current?.(parsed);
        } catch {
          // Ignore malformed frames safely.
        }
      };

      socket.onerror = () => {
        socket?.close();
      };

      socket.onclose = () => {
        if (!active) return;
        setConnectionState('disconnected');
        reconnectTimer = window.setTimeout(connect, 2500);
      };
    };

    connect();

    return () => {
      active = false;
      if (reconnectTimer) window.clearTimeout(reconnectTimer);
      socket?.close();
    };
  }, []);

  return connectionState;
}
