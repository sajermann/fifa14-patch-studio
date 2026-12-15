import { useRef, useState } from 'react'
import { cn } from '@/lib/utils'

export const SLOTS = 11

/** The run arrows of the game's "Edit positioning" (formations: attackingdirection_<i> / defensivedirection_<i>, test
 * FD1): 0 = none; attacking 1 up, 2 up-right, 3 right, 4 down-right, 5 down; defending 1 up, 2 up-left, 3 left,
 * 4 down-left, 5 down (the pitch drawn as the game draws it: own goal on the left). [dx, dy] of each. */
export const ATTACK_RUNS: Record<number, [number, number]> = { 1: [0, -1], 2: [1, -1], 3: [1, 0], 4: [1, 1], 5: [0, 1] }
export const DEFENSE_RUNS: Record<number, [number, number]> = { 1: [0, -1], 2: [-1, -1], 3: [-1, 0], 4: [-1, 1], 5: [0, 1] }

/** The color the game gives a position on its formation pitch: goalkeeper, defenders, midfielders, attackers. */
export function positionColor(code: number | undefined) {
  if (code === undefined) return '#9ca3af'
  if (code === 0) return '#f97316'
  if (code <= 8) return '#eab308'
  if (code <= 19) return '#22c55e'
  return '#3b82f6'
}

const W = 300
const H = 200
const R = 8

const clamp = (v: number) => Math.round(Math.min(0.99, Math.max(0.01, v)) * 100) / 100

function Arrow({ x, y, run, dirs, dashed, vertical }: { x: number; y: number; run: number; dirs: Record<number, [number, number]>; dashed?: boolean; vertical?: boolean }) {
  const found = dirs[run]
  if (!found) return null
  // the pitch upright (own goal at the bottom): forward is up, the left of the wide pitch is the left
  const d: [number, number] = vertical ? [found[1], -found[0]] : found
  const len = Math.hypot(d[0], d[1])
  const [ux, uy] = [d[0] / len, d[1] / len]
  const [x1, y1] = [x + ux * (R + 1), y + uy * (R + 1)]
  const [x2, y2] = [x + ux * (R + 16), y + uy * (R + 16)]
  const head = (a: number) => `${x2 - 5 * (ux * Math.cos(a) - uy * Math.sin(a))},${y2 - 5 * (uy * Math.cos(a) + ux * Math.sin(a))}`
  return (
    <g stroke="white" fill="white" opacity={dashed ? 0.75 : 1} pointerEvents="none">
      <line x1={x1} y1={y1} x2={x2} y2={y2} strokeWidth={2} strokeDasharray={dashed ? '3 2' : undefined} />
      <polygon points={`${x2},${y2} ${head(0.5)} ${head(-0.5)}`} stroke="none" />
    </g>
  )
}

/** A formation on a pitch drawn like the game's (own goal on the left; offset y = depth, left to right; offset x = side,
 * top to bottom): one dot per slot in its position's color, with its attacking (solid) and defending (dashed) run
 * arrows. With `onMove`, a dot can be dragged (offsets 0.01-0.99). `selected` / `onSelect`: the slot picked.
 * `inner` (text in the dot), `captions` (beside it), `dim` (a slot shown faded), `colors`, `onDrop` (something dragged onto a
 * slot) and `arrows={false}`: the squad's lineup drawn on the same pitch. `vertical`: the pitch upright, own goal at the
 * bottom (the squad, as the extractor), with the caption under the dot and the label under the caption. */
export function FormationPitch({
  columns,
  labels,
  selected,
  onSelect,
  onMove,
  className,
  arrows = true,
  inner,
  captions,
  dim,
  colors,
  onDrop,
  vertical = false,
}: {
  columns: Record<string, number>
  labels?: string[]
  selected?: number | null
  onSelect?: (slot: number) => void
  onMove?: (slot: number, x: number, y: number) => void
  className?: string
  arrows?: boolean
  inner?: (string | null)[]
  captions?: string[]
  dim?: boolean[]
  /** the position code whose color each dot takes, in place of its slot's (the squad: the player's own position) */
  colors?: (number | null | undefined)[]
  onDrop?: (slot: number) => void
  vertical?: boolean
}) {
  const svg = useRef<SVGSVGElement>(null)
  const [dragging, setDragging] = useState<number | null>(null)
  const [w, h] = vertical ? [H, W] : [W, H]
  // upright, the names go under the dots: a strip of grass behind the own goal line keeps the goalkeeper's on view
  const behind = vertical ? 26 : 0
  const at = (e: React.PointerEvent) => {
    const box = svg.current!.getBoundingClientRect()
    const across = (e.clientX - box.left) / box.width
    const down = ((e.clientY - box.top) / box.height) * ((h + behind) / h)
    return vertical ? { depth: clamp(1 - down), side: clamp(across) } : { depth: clamp(across), side: clamp(down) }
  }
  return (
    <svg
      ref={svg}
      viewBox={`0 0 ${w} ${h + behind}`}
      className={cn('w-full touch-none select-none rounded-md', className)}
      onPointerMove={(e) => {
        if (dragging === null || !onMove) return
        const p = at(e)
        onMove(dragging, p.side, p.depth)
      }}
      onPointerUp={() => setDragging(null)}
      onPointerLeave={() => setDragging(null)}
    >
      <rect width={w} height={h + behind} fill="#2f5d34" />
      {Array.from({ length: 6 }, (_, i) =>
        vertical ? <rect key={i} y={i * 50} height={25} width={w} fill="#356a3b" /> : <rect key={i} x={i * 50} width={25} height={h} fill="#356a3b" />,
      )}
      {vertical ? (
        <g stroke="rgba(255,255,255,0.55)" strokeWidth={1.2} fill="none">
          <rect x={2} y={2} width={w - 4} height={h - 4} />
          <line x1={2} y1={h / 2} x2={w - 2} y2={h / 2} />
          <circle cx={w / 2} cy={h / 2} r={24} />
          <rect x={w / 2 - 44} y={2} width={88} height={44} />
          <rect x={w / 2 - 44} y={h - 46} width={88} height={44} />
          <rect x={w / 2 - 18} y={2} width={36} height={14} />
          <rect x={w / 2 - 18} y={h - 16} width={36} height={14} />
        </g>
      ) : (
        <g stroke="rgba(255,255,255,0.55)" strokeWidth={1.2} fill="none">
          <rect x={2} y={2} width={W - 4} height={H - 4} />
          <line x1={W / 2} y1={2} x2={W / 2} y2={H - 2} />
          <circle cx={W / 2} cy={H / 2} r={24} />
          <rect x={2} y={H / 2 - 44} width={44} height={88} />
          <rect x={W - 46} y={H / 2 - 44} width={44} height={88} />
          <rect x={2} y={H / 2 - 18} width={14} height={36} />
          <rect x={W - 16} y={H / 2 - 18} width={14} height={36} />
        </g>
      )}
      {Array.from({ length: SLOTS }, (_, i) => {
        const depth = columns[`offset${i}y`] ?? 0.5
        const side = columns[`offset${i}x`] ?? 0.5
        const x = (vertical ? side : depth) * w
        const y = (vertical ? 1 - depth : side) * h
        return (
          <g key={i} opacity={dim?.[i] ? 0.45 : 1}>
            {arrows && <Arrow x={x} y={y} run={columns[`attackingdirection_${i}`] ?? 0} dirs={ATTACK_RUNS} vertical={vertical} />}
            {arrows && <Arrow x={x} y={y} run={columns[`defensivedirection_${i}`] ?? 0} dirs={DEFENSE_RUNS} dashed vertical={vertical} />}
            <circle
              cx={x}
              cy={y}
              r={R}
              fill={positionColor(colors?.[i] ?? columns[`position${i}`])}
              stroke={selected === i ? 'white' : 'rgba(0,0,0,0.35)'}
              strokeWidth={selected === i ? 2.5 : 1}
              className={onMove ? 'cursor-grab active:cursor-grabbing' : onSelect ? 'cursor-pointer' : undefined}
              onPointerDown={(e) => {
                onSelect?.(i)
                if (!onMove) return
                ;(e.target as SVGElement).ownerSVGElement?.setPointerCapture(e.pointerId)
                setDragging(i)
              }}
              onDragOver={onDrop ? (e) => e.preventDefault() : undefined}
              onDrop={
                onDrop
                  ? (e) => {
                      e.preventDefault()
                      onDrop(i)
                    }
                  : undefined
              }
            />
            {inner?.[i] && (
              <text x={x} y={y + 2.8} textAnchor="middle" fontSize={7.5} fontWeight={700} fill="white" pointerEvents="none" style={{ paintOrder: 'stroke' }} stroke="rgba(0,0,0,0.45)" strokeWidth={1.5}>
                {inner[i]}
              </text>
            )}
            {vertical && captions?.[i] && (
              <text x={x} y={y + R + 7.5} textAnchor="middle" fontSize={6.5} fontWeight={700} fill="white" pointerEvents="none" style={{ paintOrder: 'stroke' }} stroke="rgba(0,0,0,0.6)" strokeWidth={2}>
                {captions[i]}
              </text>
            )}
            {!vertical && captions?.[i] && (
              <text x={x < 40 ? x + R + 2 : x - R - 2} y={y + 2.3} textAnchor={x < 40 ? 'start' : 'end'} fontSize={6.5} fontWeight={700} fill="white" pointerEvents="none" style={{ paintOrder: 'stroke' }} stroke="rgba(0,0,0,0.6)" strokeWidth={2}>
                {captions[i]}
              </text>
            )}
            {labels?.[i] && (
              <text x={x} y={y + R + (vertical && captions?.[i] ? 15.5 : 9)} textAnchor="middle" fontSize={vertical ? 7 : 8} fill="white" pointerEvents="none" style={{ paintOrder: 'stroke' }} stroke="rgba(0,0,0,0.6)" strokeWidth={2}>
                {labels[i]}
              </text>
            )}
          </g>
        )
      })}
    </svg>
  )
}
