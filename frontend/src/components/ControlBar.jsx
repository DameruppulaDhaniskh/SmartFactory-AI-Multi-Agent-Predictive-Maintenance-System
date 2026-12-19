import { useState } from 'react';
import { RefreshCw, Zap } from 'lucide-react';

export default function ControlBar({
  machines,
  selectedMachine,
  latestReading,
  onInjectFault,
  onRefresh,
  isInjecting,
}) {
  const [faultMachineId, setFaultMachineId] = useState(
    machines[0]?.machine_id || 'CNC-01'
  );
  const [faultType, setFaultType] = useState('overheat');
  const [severity, setSeverity] = useState('CRITICAL');

  const activeMachineId = machines.some((m) => m.machine_id === faultMachineId)
    ? faultMachineId
    : machines[0]?.machine_id || 'CNC-01';

  const handleSubmit = async (e) => {
    e.preventDefault();
    await onInjectFault({
      machineId: activeMachineId,
      fault: faultType,
      severity,
    });
  };

  return (
    <div className="control-bar">
      <form className="control-group" onSubmit={handleSubmit}>
        <div className="control-field">
          <label className="control-label" htmlFor="fault-machine">
            Machine
          </label>
          <select
            id="fault-machine"
            className="control-select"
            value={activeMachineId}
            onChange={(e) => setFaultMachineId(e.target.value)}
          >
            {machines.map((machine) => (
              <option key={machine.machine_id} value={machine.machine_id}>
                {machine.machine_id} — {machine.name}
              </option>
            ))}
          </select>
        </div>

        <div className="control-field">
          <label className="control-label" htmlFor="fault-type">
            Fault Type
          </label>
          <select
            id="fault-type"
            className="control-select"
            value={faultType}
            onChange={(e) => setFaultType(e.target.value)}
          >
            <option value="overheat">High Temperature (Overheat)</option>
            <option value="high_vibration">High Vibration</option>
            <option value="combined">Combined Fault</option>
          </select>
        </div>

        <div className="control-field">
          <label className="control-label" htmlFor="fault-severity">
            Severity
          </label>
          <select
            id="fault-severity"
            className="control-select"
            value={severity}
            onChange={(e) => setSeverity(e.target.value)}
          >
            <option value="CRITICAL">CRITICAL (Requires Approval)</option>
            <option value="WARNING">WARNING</option>
          </select>
        </div>

        <button
          type="submit"
          className="btn btn-danger"
          disabled={isInjecting || machines.length === 0}
        >
          <Zap size={14} />
          {isInjecting ? 'Injecting...' : 'Inject Fault'}
        </button>

        <button type="button" className="btn btn-ghost" onClick={onRefresh}>
          <RefreshCw size={14} />
          Refresh
        </button>
      </form>

      <div className="kpi-strip">
        <div className="kpi-item">
          <span className="kpi-label">Selected</span>
          <span className="kpi-value" style={{ color: '#38bdf8' }}>
            {selectedMachine?.machine_id || '--'}
          </span>
        </div>
        <div className="kpi-item">
          <span className="kpi-label">Temperature</span>
          <span className="kpi-value">
            {latestReading != null
              ? `${latestReading.temperature_c.toFixed(1)}°C`
              : '--'}
          </span>
        </div>
        <div className="kpi-item">
          <span className="kpi-label">Vibration</span>
          <span className="kpi-value">
            {latestReading != null
              ? `${latestReading.vibration_mm_s.toFixed(2)} mm/s`
              : '--'}
          </span>
        </div>
        <div className="kpi-item">
          <span className="kpi-label">RPM</span>
          <span className="kpi-value">
            {latestReading?.rpm != null ? Math.round(latestReading.rpm) : '--'}
          </span>
        </div>
      </div>
    </div>
  );
}
