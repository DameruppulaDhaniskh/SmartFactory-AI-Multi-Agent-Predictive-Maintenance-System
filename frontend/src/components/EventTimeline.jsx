import { useState } from 'react';
import { Filter, ScrollText } from 'lucide-react';

const ROUTINE_EVENTS = new Set(['READING_RECEIVED', 'NORMAL_CLEARED']);

function formatEventTime(timestamp) {
  const date = new Date(timestamp);
  if (Number.isNaN(date.getTime())) return '--:--:--';
  return date.toLocaleTimeString([], {
    hour12: false,
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  });
}

function summarizeEvent(event) {
  const p = event.payload || {};
  switch (event.event_type) {
    case 'READING_RECEIVED':
      return `Temp ${Number(p.temperature_c ?? 0).toFixed(1)}°C, Vib ${Number(
        p.vibration_mm_s ?? 0
      ).toFixed(2)} mm/s`;
    case 'NORMAL_CLEARED':
      return 'Within machine thresholds — skipped LLM call.';
    case 'ANOMALY_DETECTED':
      return `${p.anomaly_type || 'Anomaly'} (${p.severity || 'N/A'}) on ${(
        p.breached_metrics || []
      ).join(', ')}`;
    case 'DUPLICATE_SUPPRESSED':
      return `Active incident reused (occurrence #${p.occurrence_count ?? '?'}); skipped LLM.`;
    case 'LLM_FALLBACK_USED':
      return 'Nemotron unavailable/offline; switched to deterministic fallback.';
    case 'PREDICTION_GENERATED':
      return `${p.likely_cause || 'Assessment generated'} (${Math.round(
        Number(p.failure_probability ?? 0) * 100
      )}% risk, source: ${p.source || 'n/a'})`;
    case 'DECISION_PROPOSED':
      return p.recommended_action || 'Maintenance action proposed.';
    case 'APPROVAL_REQUIRED':
      return 'Paused pending explicit human approval.';
    case 'HUMAN_APPROVED':
      return `Approved by ${p.decided_by || 'operator'}${
        p.comment ? `: "${p.comment}"` : ''
      }`;
    case 'HUMAN_REJECTED':
      return `Rejected by ${p.decided_by || 'operator'}${
        p.comment ? `: "${p.comment}"` : ''
      }`;
    case 'ACTION_EXECUTED':
      return p.message || p.action_taken || 'Action executed.';
    case 'ACTION_BLOCKED':
      return p.message || 'Critical action blocked by safety gate.';
    case 'WORKFLOW_FAILED':
      return 'Workflow entered FAILED state.';
    default:
      return event.event_type;
  }
}

export default function EventTimeline({ events }) {
  // Default to hiding routine normal ticks so agent decisions stay visible.
  const [showRoutine, setShowRoutine] = useState(false);

  const routineCount = events.filter((ev) => ROUTINE_EVENTS.has(ev.event_type)).length;
  const visibleEvents = showRoutine
    ? events
    : events.filter((ev) => !ROUTINE_EVENTS.has(ev.event_type));

  return (
    <section className="panel">
      <div className="panel-header">
        <div className="panel-title-wrap">
          <ScrollText size={16} color="#38bdf8" />
          <h2 className="panel-title">Multi-Agent Workflow Timeline</h2>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          {!showRoutine && routineCount > 0 && (
            <span className="panel-meta">{routineCount} routine ticks hidden</span>
          )}
          <button
            type="button"
            className="btn btn-ghost"
            style={{ padding: '4px 9px', fontSize: '0.72rem' }}
            onClick={() => setShowRoutine((prev) => !prev)}
          >
            <Filter size={12} />
            {showRoutine ? 'Hide Normal Ticks' : 'Show All Events'}
          </button>
        </div>
      </div>

      <div className="panel-body">
        {visibleEvents.length === 0 ? (
          <div className="empty-state">
            {showRoutine
              ? 'Waiting for workflow events...'
              : 'No anomalies or agent decisions yet. Inject a fault above or click "Show All Events" to inspect routine ticks.'}
          </div>
        ) : (
          <div className="scroll-list">
            {visibleEvents.map((event) => (
              <div key={event.event_id} className="event-item">
                <div className="event-time">{formatEventTime(event.timestamp)}</div>
                <div className="event-main">
                  <div className="event-head">
                    <span className="event-agent">{event.agent_name}</span>
                    <span className="event-type">{event.event_type}</span>
                    <span className="event-machine">{event.machine_id}</span>
                  </div>
                  <div className="event-summary">{summarizeEvent(event)}</div>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </section>
  );
}
