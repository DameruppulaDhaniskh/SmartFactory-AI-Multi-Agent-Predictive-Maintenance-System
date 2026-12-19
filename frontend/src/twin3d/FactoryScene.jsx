import { useMemo, useRef } from 'react';
import { Canvas, useFrame } from '@react-three/fiber';
import { Grid, Html, OrbitControls } from '@react-three/drei';
import { Box } from 'lucide-react';

const STATUS_COLORS = {
  normal: '#22c55e',
  warning: '#f59e0b',
  critical: '#ef4444',
};

function getMachineVisualStatus(latestReading, activeIncident) {
  if (
    activeIncident?.status === 'PENDING_APPROVAL' ||
    activeIncident?.severity === 'CRITICAL' ||
    latestReading?.status === 'CRITICAL'
  ) {
    return 'critical';
  }
  if (activeIncident?.severity === 'WARNING' || latestReading?.status === 'WARNING') {
    return 'warning';
  }
  return 'normal';
}

function MachineGeometry({ machineType, statusColor, beaconRef }) {
  switch (machineType) {
    case 'hydraulic_press':
      return (
        <group>
          <mesh position={[0, 0.25, 0]} castShadow receiveShadow>
            <boxGeometry args={[1.6, 0.5, 1.4]} />
            <meshStandardMaterial color="#25354d" metalness={0.55} roughness={0.45} />
          </mesh>
          <mesh position={[-0.6, 1.25, 0]} castShadow>
            <boxGeometry args={[0.25, 1.6, 0.3]} />
            <meshStandardMaterial color="#334866" metalness={0.6} roughness={0.4} />
          </mesh>
          <mesh position={[0.6, 1.25, 0]} castShadow>
            <boxGeometry args={[0.25, 1.6, 0.3]} />
            <meshStandardMaterial color="#334866" metalness={0.6} roughness={0.4} />
          </mesh>
          <mesh position={[0, 1.85, 0]} castShadow>
            <boxGeometry args={[1.55, 0.45, 0.85]} />
            <meshStandardMaterial color="#1f2e45" metalness={0.5} roughness={0.45} />
          </mesh>
          <mesh position={[0, 1.2, 0]} castShadow>
            <cylinderGeometry args={[0.22, 0.22, 0.85, 16]} />
            <meshStandardMaterial color="#94a3b8" metalness={0.85} roughness={0.2} />
          </mesh>
          <mesh ref={beaconRef} position={[0, 2.32, 0]}>
            <sphereGeometry args={[0.16, 16, 16]} />
            <meshStandardMaterial
              color={statusColor}
              emissive={statusColor}
              emissiveIntensity={1.2}
            />
          </mesh>
        </group>
      );

    case 'industrial_oven':
      return (
        <group>
          <mesh position={[0, 0.9, 0]} castShadow receiveShadow>
            <boxGeometry args={[1.9, 1.8, 1.4]} />
            <meshStandardMaterial color="#263246" metalness={0.45} roughness={0.55} />
          </mesh>
          <mesh position={[0, 0.9, 0.72]}>
            <boxGeometry args={[1.2, 1.0, 0.08]} />
            <meshStandardMaterial
              color={statusColor}
              emissive={statusColor}
              emissiveIntensity={0.45}
              metalness={0.3}
              roughness={0.35}
            />
          </mesh>
          <mesh position={[0.55, 2.05, -0.25]} castShadow>
            <cylinderGeometry args={[0.16, 0.2, 0.6, 16]} />
            <meshStandardMaterial color="#475569" metalness={0.65} roughness={0.35} />
          </mesh>
          <mesh ref={beaconRef} position={[-0.6, 2.05, 0.3]}>
            <cylinderGeometry args={[0.13, 0.13, 0.28, 16]} />
            <meshStandardMaterial
              color={statusColor}
              emissive={statusColor}
              emissiveIntensity={1.2}
            />
          </mesh>
        </group>
      );

    case 'conveyor_motor':
      return (
        <group>
          <mesh position={[0, 0.45, 0]} castShadow receiveShadow>
            <boxGeometry args={[2.1, 0.25, 0.95]} />
            <meshStandardMaterial color="#1f2d42" metalness={0.5} roughness={0.55} />
          </mesh>
          <mesh position={[-0.75, 0.22, 0]}>
            <boxGeometry args={[0.18, 0.44, 0.85]} />
            <meshStandardMaterial color="#334866" metalness={0.55} roughness={0.45} />
          </mesh>
          <mesh position={[0.75, 0.22, 0]}>
            <boxGeometry args={[0.18, 0.44, 0.85]} />
            <meshStandardMaterial color="#334866" metalness={0.55} roughness={0.45} />
          </mesh>
          <mesh position={[0, 0.85, 0]} rotation={[0, 0, Math.PI / 2]} castShadow>
            <cylinderGeometry args={[0.32, 0.32, 0.95, 20]} />
            <meshStandardMaterial color="#3b506f" metalness={0.65} roughness={0.35} />
          </mesh>
          <mesh ref={beaconRef} position={[0, 1.42, 0]}>
            <sphereGeometry args={[0.16, 16, 16]} />
            <meshStandardMaterial
              color={statusColor}
              emissive={statusColor}
              emissiveIntensity={1.2}
            />
          </mesh>
        </group>
      );

    default: // cnc_mill
      return (
        <group>
          <mesh position={[0, 0.3, 0]} castShadow receiveShadow>
            <boxGeometry args={[1.65, 0.6, 1.35]} />
            <meshStandardMaterial color="#25354d" metalness={0.5} roughness={0.45} />
          </mesh>
          <mesh position={[0, 1.15, -0.25]} castShadow>
            <boxGeometry args={[1.1, 1.1, 0.75]} />
            <meshStandardMaterial color="#304564" metalness={0.55} roughness={0.4} />
          </mesh>
          <mesh position={[0, 1.1, 0.3]} castShadow>
            <cylinderGeometry args={[0.16, 0.12, 0.65, 16]} />
            <meshStandardMaterial color="#cbd5e1" metalness={0.85} roughness={0.2} />
          </mesh>
          <mesh ref={beaconRef} position={[0, 1.98, -0.2]}>
            <cylinderGeometry args={[0.13, 0.13, 0.32, 16]} />
            <meshStandardMaterial
              color={statusColor}
              emissive={statusColor}
              emissiveIntensity={1.2}
            />
          </mesh>
        </group>
      );
  }
}

function MachineNode({
  machine,
  position,
  latestReading,
  activeIncident,
  isSelected,
  onSelect,
}) {
  const groupRef = useRef(null);
  const beaconRef = useRef(null);
  const visualStatus = getMachineVisualStatus(latestReading, activeIncident);
  const statusColor = STATUS_COLORS[visualStatus];

  useFrame(({ clock }) => {
    const t = clock.getElapsedTime();
    if (beaconRef.current?.material) {
      beaconRef.current.material.emissiveIntensity =
        visualStatus === 'critical'
          ? 1.0 + Math.sin(t * 7.0) * 0.9
          : visualStatus === 'warning'
            ? 0.9 + Math.sin(t * 3.5) * 0.35
            : 0.75;
    }
    if (groupRef.current) {
      const targetScale =
        visualStatus === 'critical'
          ? 1.0 + Math.sin(t * 6.0) * 0.025
          : 1.0;
      groupRef.current.scale.setScalar(targetScale);
    }
  });

  const tempText =
    latestReading != null ? `${latestReading.temperature_c.toFixed(1)}°C` : '--';
  const vibText =
    latestReading != null ? `${latestReading.vibration_mm_s.toFixed(2)} mm/s` : '--';

  return (
    <group position={position}>
      {/* Selection ring on factory floor */}
      <mesh
        rotation={[-Math.PI / 2, 0, 0]}
        position={[0, 0.015, 0]}
        onClick={(e) => {
          e.stopPropagation();
          onSelect(machine.machine_id);
        }}
      >
        <ringGeometry args={[1.15, 1.38, 36]} />
        <meshBasicMaterial
          color={isSelected ? '#38bdf8' : statusColor}
          transparent
          opacity={isSelected ? 0.9 : 0.42}
        />
      </mesh>

      {/* Machine base pad */}
      <mesh position={[0, 0.02, 0]} receiveShadow>
        <cylinderGeometry args={[1.12, 1.16, 0.04, 32]} />
        <meshStandardMaterial color="#101a2a" roughness={0.85} metalness={0.2} />
      </mesh>

      <group
        ref={groupRef}
        onClick={(e) => {
          e.stopPropagation();
          onSelect(machine.machine_id);
        }}
      >
        <MachineGeometry
          machineType={machine.machine_type}
          statusColor={statusColor}
          beaconRef={beaconRef}
        />
      </group>

      <Html position={[0, 2.75, 0]} center distanceFactor={11}>
        <div
          className={`twin-label ${isSelected ? 'selected' : ''}`}
          onClick={() => onSelect(machine.machine_id)}
        >
          <div className="twin-label-head">
            <span>{machine.machine_id}</span>
            <span
              style={{
                width: 8,
                height: 8,
                borderRadius: '50%',
                background: statusColor,
                display: 'inline-block',
                boxShadow: `0 0 8px ${statusColor}`,
              }}
            />
          </div>
          <div className="twin-label-metrics">
            <span>{tempText}</span>
            <span>{vibText}</span>
          </div>
        </div>
      </Html>
    </group>
  );
}

export default function FactoryScene({
  machines,
  latestByMachine,
  activeIncidentByMachine,
  selectedMachineId,
  onSelectMachine,
}) {
  // Arrange machines cleanly in a 2x2 factory cell (scales if more are added).
  const positions = useMemo(() => {
    const cols = 2;
    const spacingX = 4.6;
    const spacingZ = 4.2;
    return machines.map((machine, idx) => {
      const col = idx % cols;
      const row = Math.floor(idx / cols);
      const totalRows = Math.ceil(machines.length / cols);
      return {
        machine,
        position: [
          (col - (cols - 1) / 2) * spacingX,
          0,
          (row - (totalRows - 1) / 2) * spacingZ,
        ],
      };
    });
  }, [machines]);

  return (
    <section className="panel">
      <div className="panel-header">
        <div className="panel-title-wrap">
          <Box size={16} color="#38bdf8" />
          <h2 className="panel-title">3D Factory Floor — Digital Twin</h2>
        </div>
        <span className="panel-meta">Click a machine to inspect telemetry</span>
      </div>

      <div className="twin-container">
        <Canvas
          shadows
          camera={{ position: [6.8, 6.2, 8.2], fov: 42 }}
          dpr={[1, 2]}
        >
          <color attach="background" args={['#080d16']} />
          <ambientLight intensity={0.65} />
          <directionalLight
            position={[8, 12, 6]}
            intensity={1.25}
            castShadow
            shadow-mapSize-width={1024}
            shadow-mapSize-height={1024}
          />
          <pointLight position={[-6, 6, -4]} intensity={0.5} color="#38bdf8" />

          <Grid
            position={[0, 0, 0]}
            args={[24, 24]}
            cellSize={1}
            cellThickness={0.5}
            cellColor="#1c2c44"
            sectionSize={4}
            sectionThickness={1}
            sectionColor="#294061"
            fadeDistance={24}
            infiniteGrid
          />

          {positions.map(({ machine, position }) => (
            <MachineNode
              key={machine.machine_id}
              machine={machine}
              position={position}
              latestReading={latestByMachine[machine.machine_id]}
              activeIncident={activeIncidentByMachine[machine.machine_id]}
              isSelected={selectedMachineId === machine.machine_id}
              onSelect={onSelectMachine}
            />
          ))}

          <OrbitControls
            enableDamping
            dampingFactor={0.08}
            minDistance={5}
            maxDistance={18}
            maxPolarAngle={Math.PI / 2.1}
          />
        </Canvas>

        <div className="twin-disclaimer">Three.js Digital Twin Prototype</div>

        <div className="twin-legend">
          <span className="legend-item">
            <span className="legend-swatch" style={{ background: '#22c55e' }} />
            Normal
          </span>
          <span className="legend-item">
            <span className="legend-swatch" style={{ background: '#f59e0b' }} />
            Warning
          </span>
          <span className="legend-item">
            <span className="legend-swatch" style={{ background: '#ef4444' }} />
            Critical / Pending Approval
          </span>
        </div>
      </div>
    </section>
  );
}
