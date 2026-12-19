import { useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  ShieldAlert,
  Sparkles,
  XCircle,
} from 'lucide-react';

function getStatusBadgeClass(status) {
  if (status === 'PENDING_APPROVAL') return 'badge badge-critical';
  if (status === 'RESOLVED') return 'badge badge-normal';
  if (status === 'REJECTED' || status === 'FAILED') return 'badge badge-warning';
  return 'badge badge-cyan';
}

export default function IncidentsPanel({
  incidents,
  incidentInsights,
  onApprove,
  busyIncidentId,
}) {
  const [notesById, setNotesById] = useState({});

  const pendingCount = incidents.filter(
    (inc) => inc.status === 'PENDING_APPROVAL'
  ).length;

  const handleDecision = async (incidentId, approved) => {
    const notes = notesById[incidentId] || '';
    await onApprove(incidentId, approved, notes);
    setNotesById((prev) => ({ ...prev, [incidentId]: '' }));
  };

  return (
    <section className="panel">
      <div className="panel-header">
        <div className="panel-title-wrap">
          <ShieldAlert size={16} color={pendingCount > 0 ? '#ef4444' : '#38bdf8'} />
          <h2 className="panel-title">Incidents &amp; Human Approval</h2>
        </div>
        <span className={pendingCount > 0 ? 'badge badge-critical' : 'badge'}>
          {pendingCount > 0 ? `${pendingCount} awaiting approval` : `${incidents.length} tracked`}
        </span>
      </div>

      <div className="panel-body">
        {incidents.length === 0 ? (
          <div className="empty-state">
            No incidents yet. Inject a fault above to watch the 4-agent workflow pause
            critical actions for human approval.
          </div>
        ) : (
          <div className="scroll-list">
            {incidents.map((incident) => {
              const insights = incidentInsights[incident.incident_id] || {};
              const prediction = insights.prediction;
              const decision = insights.decision;
              const isPending = incident.status === 'PENDING_APPROVAL';
              const isBusy = busyIncidentId === incident.incident_id;

              return (
                <article
                  key={incident.incident_id}
                  className={`incident-card ${isPending ? 'pending' : ''}`}
                >
                  <div className="incident-top">
                    <div className="incident-id-row">
                      <AlertTriangle
                        size={15}
                        color={incident.severity === 'CRITICAL' ? '#ef4444' : '#f59e0b'}
                      />
                      <span className="mono">{incident.machine_id}</span>
                      <span>{incident.anomaly_type}</span>
                      <span className="badge">{incident.severity}</span>
                    </div>
                    <span className={getStatusBadgeClass(incident.status)}>
                      {isPending && <span className="pulse-dot" />}
                      {incident.status}
                    </span>
                  </div>

                  <div className="incident-meta">
                    <span>Temp: {incident.latest_temperature_c.toFixed(1)}°C</span>
                    <span>Vib: {incident.latest_vibration_mm_s.toFixed(2)} mm/s</span>
                    <span>Occurrences: {incident.occurrence_count}</span>
                    <span>ID: {incident.incident_id.slice(0, 8)}</span>
                  </div>

                  {prediction && (
                    <div className="incident-detail">
                      <div
                        style={{
                          display: 'flex',
                          alignItems: 'center',
                          justifyContent: 'space-between',
                          gap: 8,
                          marginBottom: 3,
                        }}
                      >
                        <strong>Predictive Root Cause</strong>
                        <span className="badge badge-cyan" style={{ padding: '2px 7px' }}>
                          <Sparkles size={11} />
                          {prediction.source === 'nemotron'
                            ? 'Nemotron'
                            : 'Deterministic Fallback'}
                        </span>
                      </div>
                      <div>{prediction.likely_cause}</div>
                      <div style={{ color: '#64748b', marginTop: 3, fontSize: '0.72rem' }}>
                        Failure probability:{' '}
                        <span className="mono">
                          {Math.round(prediction.failure_probability * 100)}%
                        </span>{' '}
                        · {prediction.reasoning_summary}
                      </div>
                    </div>
                  )}

                  {decision && (
                    <div className="incident-detail">
                      <strong>Recommended Action:</strong> {decision.recommended_action}
                      <div style={{ color: '#64748b', marginTop: 3, fontSize: '0.72rem' }}>
                        Risk: <span className="mono">{decision.risk_level}</span> ·{' '}
                        {decision.rule_reason}
                      </div>
                    </div>
                  )}

                  {isPending && (
                    <div className="approval-actions">
                      <input
                        type="text"
                        className="notes-input"
                        placeholder="Optional operator notes..."
                        value={notesById[incident.incident_id] || ''}
                        onChange={(e) =>
                          setNotesById((prev) => ({
                            ...prev,
                            [incident.incident_id]: e.target.value,
                          }))
                        }
                        disabled={isBusy}
                      />
                      <button
                        type="button"
                        className="btn btn-approve"
                        disabled={isBusy}
                        onClick={() => handleDecision(incident.incident_id, true)}
                      >
                        <CheckCircle2 size={14} />
                        Approve
                      </button>
                      <button
                        type="button"
                        className="btn btn-reject"
                        disabled={isBusy}
                        onClick={() => handleDecision(incident.incident_id, false)}
                      >
                        <XCircle size={14} />
                        Reject
                      </button>
                    </div>
                  )}

                  {incident.approval && (
                    <div
                      style={{
                        fontSize: '0.72rem',
                        color: incident.approval.approved ? '#86efac' : '#fca5a5',
                      }}
                    >
                      {incident.approval.approved ? 'Approved' : 'Rejected'} by{' '}
                      <strong>{incident.approval.decided_by}</strong>
                      {incident.approval.comment
                        ? ` — "${incident.approval.comment}"`
                        : ''}
                    </div>
                  )}
                </article>
              );
            })}
          </div>
        )}
      </div>
    </section>
  );
}
