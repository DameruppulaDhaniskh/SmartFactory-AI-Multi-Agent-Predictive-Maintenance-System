import { Activity } from 'lucide-react';
import {
  CartesianGrid,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';

function formatShortTime(timestamp) {
  if (!timestamp) return '';
  const date = new Date(timestamp);
  if (Number.isNaN(date.getTime())) return '';
  return date.toLocaleTimeString([], {
    hour12: false,
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  });
}

function CustomTooltip({ active, payload, label, unit }) {
  if (!active || !payload?.length) return null;
  const value = payload[0].value;
  return (
    <div
      style={{
        background: '#0b1220',
        border: '1px solid #2d4263',
        borderRadius: 8,
        padding: '6px 10px',
        fontSize: '0.74rem',
        fontFamily: 'var(--font-mono)',
      }}
    >
      <div style={{ color: '#8fa3bf', marginBottom: 2 }}>{label}</div>
      <div style={{ color: '#e6eef8', fontWeight: 700 }}>
        {Number(value).toFixed(2)} {unit}
      </div>
    </div>
  );
}

export default function TelemetryCharts({
  machines,
  selectedMachine,
  readings,
  onSelectMachine,
}) {
  const chartData = readings
    .slice(-30)
    .map((reading) => ({
      time: formatShortTime(reading.timestamp),
      temperature_c: reading.temperature_c,
      vibration_mm_s: reading.vibration_mm_s,
    }));

  const tempMax = selectedMachine
    ? Math.max(
        selectedMachine.temp_critical_c * 1.18,
        ...chartData.map((d) => d.temperature_c),
        0
      )
    : 100;

  const vibMax = selectedMachine
    ? Math.max(
        selectedMachine.vibration_critical_mm_s * 1.25,
        ...chartData.map((d) => d.vibration_mm_s),
        0
      )
    : 10;

  return (
    <section className="panel">
      <div className="panel-header">
        <div className="panel-title-wrap">
          <Activity size={16} color="#38bdf8" />
          <h2 className="panel-title">Live Telemetry</h2>
        </div>
        <div className="machine-tabs">
          {machines.map((machine) => (
            <button
              key={machine.machine_id}
              type="button"
              className={`machine-tab ${
                selectedMachine?.machine_id === machine.machine_id ? 'active' : ''
              }`}
              onClick={() => onSelectMachine(machine.machine_id)}
            >
              {machine.machine_id}
            </button>
          ))}
        </div>
      </div>

      <div className="panel-body charts-stack">
        {!selectedMachine ? (
          <div className="empty-state">Waiting for machine configuration...</div>
        ) : (
          <>
            <div className="chart-card">
              <div className="chart-header">
                <span className="chart-title">
                  Temperature (°C) — {selectedMachine.name}
                </span>
                <span className="chart-thresholds">
                  Warn {selectedMachine.temp_warning_c}°C · Crit{' '}
                  {selectedMachine.temp_critical_c}°C
                </span>
              </div>
              <div style={{ width: '100%', height: 145 }}>
                <ResponsiveContainer>
                  <LineChart data={chartData}>
                    <CartesianGrid stroke="#1b2940" strokeDasharray="3 3" />
                    <XAxis
                      dataKey="time"
                      tick={{ fill: '#64748b', fontSize: 10 }}
                      minTickGap={22}
                    />
                    <YAxis
                      domain={[0, Math.ceil(tempMax)]}
                      tick={{ fill: '#64748b', fontSize: 10 }}
                      width={36}
                    />
                    <Tooltip content={<CustomTooltip unit="°C" />} />
                    <ReferenceLine
                      y={selectedMachine.temp_warning_c}
                      stroke="#f59e0b"
                      strokeDasharray="4 4"
                    />
                    <ReferenceLine
                      y={selectedMachine.temp_critical_c}
                      stroke="#ef4444"
                      strokeDasharray="4 4"
                    />
                    <Line
                      type="monotone"
                      dataKey="temperature_c"
                      stroke="#38bdf8"
                      strokeWidth={2}
                      dot={{ r: 2 }}
                      isAnimationActive={false}
                    />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </div>

            <div className="chart-card">
              <div className="chart-header">
                <span className="chart-title">
                  Vibration (mm/s) — {selectedMachine.name}
                </span>
                <span className="chart-thresholds">
                  Warn {selectedMachine.vibration_warning_mm_s} · Crit{' '}
                  {selectedMachine.vibration_critical_mm_s} mm/s
                </span>
              </div>
              <div style={{ width: '100%', height: 145 }}>
                <ResponsiveContainer>
                  <LineChart data={chartData}>
                    <CartesianGrid stroke="#1b2940" strokeDasharray="3 3" />
                    <XAxis
                      dataKey="time"
                      tick={{ fill: '#64748b', fontSize: 10 }}
                      minTickGap={22}
                    />
                    <YAxis
                      domain={[0, Number(vibMax.toFixed(1))]}
                      tick={{ fill: '#64748b', fontSize: 10 }}
                      width={36}
                    />
                    <Tooltip content={<CustomTooltip unit="mm/s" />} />
                    <ReferenceLine
                      y={selectedMachine.vibration_warning_mm_s}
                      stroke="#f59e0b"
                      strokeDasharray="4 4"
                    />
                    <ReferenceLine
                      y={selectedMachine.vibration_critical_mm_s}
                      stroke="#ef4444"
                      strokeDasharray="4 4"
                    />
                    <Line
                      type="monotone"
                      dataKey="vibration_mm_s"
                      stroke="#a78bfa"
                      strokeWidth={2}
                      dot={{ r: 2 }}
                      isAnimationActive={false}
                    />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </div>
          </>
        )}
      </div>
    </section>
  );
}
