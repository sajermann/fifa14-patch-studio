import * as THREE from 'three'
import { areaOf, benchOf, TEAMS } from '@/components/stadium/sidelineDrawing'

// The substitutes and the coaches of a stadium's sideline inside its 3D preview (meters of the scene). What is behind a
// wall or inside the ground still shows, faintly.

export interface SidelineValue {
  areas: number[] | null
  benches: number[] | null
}

type Vec3 = [number, number, number]
const COLORS = { home: '#38bdf8', away: '#fb923c' }
const SIDELINE = 34
const SKIN = '#f2c9a5'
const sideOf = (v: number) => (v < 0 ? -1 : 1)

/** The middle of a team's substitutes, else of its coach's area, else of where a bench usually is. */
function spot({ areas, benches }: SidelineValue, team: number): Vec3 {
  if (benches) {
    const bench = benchOf(benches, team * 5)
    return [bench.along[1], bench.height, sideOf(benches[team * 5 + 3]) * (SIDELINE + bench.off)]
  }
  if (areas) {
    const area = areaOf(areas, team)
    return [(area.along[0] + area.along[1]) / 2, 0, sideOf(areas[1]) * (SIDELINE + (area.off[0] + area.off[1]) / 2)]
  }
  return [team ? 8 : -8, 0, -SIDELINE - 6]
}

/** Where the camera stands to look at a team's bench: on the pitch's side of it. */
export function benchView(value: SidelineValue, team: number): { camera: Vec3; target: Vec3 } {
  const [x, y, z] = spot(value, team)
  const s = sideOf(z)
  return { camera: [x + 1.5, Math.max(y, 0) + 2.6, z - s * 6.5], target: [x, y + 0.7, z] }
}

/** Where the camera stands to see both coaches' areas and benches: over the pitch, in front of the halfway line. */
export function coachesView({ areas, benches }: SidelineValue): { camera: Vec3; target: Vec3 } {
  const s = areas ? sideOf(areas[1]) : benches ? sideOf(benches[3]) : -1
  const reach = Math.max(6, ...(areas ? [0, 1].flatMap((team) => areaOf(areas, team).along.map(Math.abs)) : []), ...(benches ? [benches[1], benches[6]].map((x) => Math.abs(x) / 100) : []))
  const away = Math.max(14, reach * 2.4)
  return { camera: [0, away * 0.5, s * (SIDELINE + 2 - away)], target: [0, 0, s * (SIDELINE + 2)] }
}

function Part({ position, args, color, kind = 'box' }: { position: Vec3; args: Vec3; color: string; kind?: 'box' | 'ball' }) {
  const shape = kind === 'ball' ? <sphereGeometry args={[args[0], 16, 12]} /> : <boxGeometry args={args} />
  return (
    <group position={position}>
      <mesh>
        {shape}
        <meshBasicMaterial color={color} />
      </mesh>
      <mesh renderOrder={10}>
        {shape}
        <meshBasicMaterial color={color} transparent opacity={0.3} depthTest={false} depthWrite={false} />
      </mesh>
    </group>
  )
}

/** Someone sitting: the marker is on the floor in front of the seat (0.45 m high, it begins 0.17 m behind). */
function Seated({ position, turned, color }: { position: Vec3; turned: boolean; color: string }) {
  return (
    <group position={position} rotation={[0, turned ? Math.PI : 0, 0]}>
      <Part position={[0, 0.24, 0]} args={[0.3, 0.48, 0.12]} color={SKIN} />
      <Part position={[0, 0.54, -0.2]} args={[0.36, 0.15, 0.5]} color="#e5e7eb" />
      <Part position={[0, 0.85, -0.38]} args={[0.4, 0.55, 0.22]} color={color} />
      <Part position={[0, 1.27, -0.36]} args={[0.12, 0, 0]} color={SKIN} kind="ball" />
    </group>
  )
}

function Standing({ position, color }: { position: Vec3; color: string }) {
  return (
    <group position={position}>
      <Part position={[0, 0.43, 0]} args={[0.32, 0.86, 0.2]} color="#1f2937" />
      <Part position={[0, 1.17, 0]} args={[0.44, 0.62, 0.24]} color={color} />
      <Part position={[0, 1.64, 0]} args={[0.12, 0, 0]} color={SKIN} kind="ball" />
    </group>
  )
}

export function SidelineFigures({ areas, benches }: SidelineValue) {
  return (
    <>
      {TEAMS.map(({ key }, team) => {
        const color = COLORS[key]
        const bench = benches && benchOf(benches, team * 5)
        const benchSide = benches ? sideOf(benches[team * 5 + 3]) : -1
        const area = areas && areaOf(areas, team)
        const areaSide = areas ? sideOf(areas[1]) : -1
        return (
          <group key={key}>
            {bench?.along.map((x, i) => <Seated key={i} position={[x, bench.height, benchSide * (SIDELINE + bench.off)]} turned={benchSide > 0} color={color} />)}
            {area && (
              <group position={[(area.along[0] + area.along[1]) / 2, 0.05, areaSide * (SIDELINE + (area.off[0] + area.off[1]) / 2)]}>
                <mesh rotation={[-Math.PI / 2, 0, 0]} renderOrder={5}>
                  <planeGeometry args={[area.along[1] - area.along[0], area.off[1] - area.off[0]]} />
                  <meshBasicMaterial color={color} transparent opacity={0.45} side={THREE.DoubleSide} depthWrite={false} />
                </mesh>
                <Standing position={[0, 0, 0]} color={color} />
              </group>
            )}
          </group>
        )
      })}
    </>
  )
}
