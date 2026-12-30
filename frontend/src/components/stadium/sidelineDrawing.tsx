import { useI18n } from '@/i18n'

// Where the coaches stand and the substitutes sit (backend: f14mod.technical_areas and f14mod.bench_seats). The coaches'
// value is [x1, y1, x2, y2] of each area (areaAt: which is of which team); the substitutes' is [x1, x2, x3, z, y] of the home
// team, then of the away one: cm of the game, along the sideline from the middle, across the pitch (the sideline is at
// 3400, the benches' side usually the negative one) and up. The screen shows meters, seen from above like the 3D preview.

export const TECHNICAL_AREAS = 'technical_areas'
export const BENCH_SEATS = 'bench_seats'
const SIDELINE = 3400
export const HALF_LENGTH = 52.5 // m: to the end of the pitch
export const STRIP = 12 // m shown off the sideline (more when something is farther)
const SEATS = 3
export const TEAMS = [
  { key: 'home', fill: 'fill-sky-500/70 stroke-sky-300' },
  { key: 'away', fill: 'fill-orange-500/70 stroke-orange-300' },
] as const

export interface Area {
  /** m along the sideline, left to right on the screen (0 = the middle of the pitch) */
  along: [number, number]
  /** m from the sideline (negative = on the pitch) */
  off: [number, number]
}

export interface Bench {
  /** m along the sideline of each substitute, left to right on the screen */
  along: number[]
  off: number
  /** m from the pitch's level to the floor of the bench */
  height: number
}

const cm = (m: number) => Math.round(m * 100)
const side = (v: number) => (v < 0 ? -1 : 1)

/** Where a team's area is in the value: the first one is at the bigger x, so with the benches on the negative side it is
 * the one in front of the away team's bench. */
export const areaAt = (value: number[], team: number) => (value[1] < 0 ? 1 - team : team) * 4

export function areaOf(value: number[], team: number): Area {
  const at = areaAt(value, team)
  const [x1, y1, x2, y2] = value.slice(at, at + 4)
  const off = [y1, y2].map((y) => (side(y1) * y - SIDELINE) / 100).sort((a, b) => a - b)
  const along = [x1 / 100, x2 / 100].sort((a, b) => a - b)
  return { along: along as [number, number], off: off as [number, number] }
}

/** The value with one coach's area changed (it stays on the side of the pitch it is on). */
function withArea(value: number[], team: number, { along, off }: Area): number[] {
  const at = areaAt(value, team)
  const s = side(value[at + 1])
  const ys = off.map((m) => s * (SIDELINE + cm(m))).sort((a, b) => b - a)
  const next = [...value]
  next.splice(at, 4, cm(along[1]), ys[0], cm(along[0]), ys[1])
  return next
}

export function benchOf(value: number[], at: number): Bench {
  const z = value[at + SEATS]
  return { along: value.slice(at, at + SEATS).map((x) => x / 100), off: (Math.abs(z) - SIDELINE) / 100, height: value[at + SEATS + 1] / 100 }
}

/** The value with one team's bench changed (it stays on the side of the pitch it is on). */
function withBench(value: number[], at: number, { along, off, height }: Bench): number[] {
  const next = [...value]
  next.splice(at, SEATS + 2, ...along.map(cm), side(value[at + SEATS]) * (SIDELINE + cm(off)), cm(height))
  return next
}

// The two teams are usually the mirror of each other: the same distances, one to each side of the middle.
const flip = (along: number[]) => along.map((v) => 0 - v).reverse()
const near = (a: number[], b: number[]) => a.every((v, i) => Math.abs(v - b[i]) < 0.15) // m: set by eye

export function areasMirrored(value: number[]): boolean {
  const [home, away] = [areaOf(value, 0), areaOf(value, 1)]
  return near(home.along, flip(away.along)) && near(home.off, away.off)
}

export function benchesMirrored(value: number[]): boolean {
  const [home, away] = [benchOf(value, 0), benchOf(value, 5)]
  return near([...home.along, home.off, home.height], [...flip(away.along), away.off, away.height])
}

/** The value with what changed in one coach's area; `mirror` = the same change in the other one, mirrored. */
export function changeAreas(value: number[], team: number, change: Partial<Area>, mirror: boolean): number[] {
  const next = withArea(value, team, { ...areaOf(value, team), ...change })
  if (!mirror) return next
  const other = 1 - team
  return withArea(next, other, { ...areaOf(value, other), ...change, ...(change.along && { along: flip(change.along) as [number, number] }) })
}

/** The value with what changed in one team's bench; `mirror` = the same change in the other one, mirrored. */
export function changeBenches(value: number[], team: number, change: Partial<Bench>, mirror: boolean): number[] {
  const next = withBench(value, team * 5, { ...benchOf(value, team * 5), ...change })
  if (!mirror) return next
  const other = (1 - team) * 5
  return withBench(next, other, { ...benchOf(value, other), ...change, ...(change.along && { along: flip(change.along) }) })
}

/** The benches' side of the pitch from above, with the coaches' areas and the substitutes. */
export function SidelineDrawing({ areas, benches }: { areas: number[] | null; benches: number[] | null }) {
  const { t } = useI18n()
  const shownAreas = areas ? TEAMS.map((c, i) => ({ ...c, ...areaOf(areas, i) })) : []
  const shownBenches = benches ? TEAMS.map((c, i) => ({ ...c, ...benchOf(benches, i * 5) })) : []
  const below = benches ? benches[SEATS] > 0 : areas ? areas[1] > 0 : false // the benches are on the near side of the preview
  const strip = Math.max(STRIP, ...shownAreas.map((a) => a.off[1] + 1), ...shownBenches.map((b) => b.off + 1.5))
  const grass = 16
  const line = below ? grass : strip
  const width = 2 * HALF_LENGTH + 4
  return (
    <svg viewBox={`${-width / 2} 0 ${width} ${strip + grass}`} role="img" aria-label={t('sideline.above')} className="w-full rounded-md border bg-muted/40">
      <rect x={-HALF_LENGTH} y={below ? 0 : line} width={2 * HALF_LENGTH} height={grass} className="fill-emerald-700" />
      <g className="fill-none stroke-white/80" strokeWidth={0.25}>
        <line x1={-HALF_LENGTH} x2={HALF_LENGTH} y1={line} y2={line} />
        <line x1={0} x2={0} y1={below ? 0 : line} y2={below ? line : line + grass} />
        <line x1={-HALF_LENGTH} x2={-HALF_LENGTH} y1={below ? 0 : line} y2={below ? line : line + grass} />
        <line x1={HALF_LENGTH} x2={HALF_LENGTH} y1={below ? 0 : line} y2={below ? line : line + grass} />
      </g>
      {shownAreas.map((a) => (
        <rect key={a.key} x={a.along[0]} width={a.along[1] - a.along[0]} y={below ? line + a.off[0] : line - a.off[1]} height={a.off[1] - a.off[0]} strokeWidth={0.2} className={a.fill}>
          <title>{`${t('technicalAreas.title')}: ${t(`sideline.${a.key}`)}`}</title>
        </rect>
      ))}
      {shownBenches.flatMap((b) =>
        b.along.map((x, i) => (
          <circle key={`${b.key}-${i}`} cx={x} cy={below ? line + b.off : line - b.off} r={0.45} strokeWidth={0.15} className={b.fill}>
            <title>{`${t('benchSeats.title')}: ${t(`sideline.${b.key}`)}`}</title>
          </circle>
        )),
      )}
    </svg>
  )
}
