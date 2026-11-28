import { positionColor } from './FormationPitch'

// where each position code stands on a small pitch drawn as the game draws it (own goal on the left, the team's
// right side at the bottom): [depth 0-1, side 0-1]
const SPOT: Record<number, [number, number]> = {
  0: [0.05, 0.5], 1: [0.18, 0.5],
  2: [0.36, 0.92], 3: [0.26, 0.88], 4: [0.2, 0.65], 5: [0.2, 0.5], 6: [0.2, 0.35], 7: [0.26, 0.12], 8: [0.36, 0.08],
  9: [0.4, 0.65], 10: [0.4, 0.5], 11: [0.4, 0.35],
  12: [0.56, 0.88], 13: [0.52, 0.65], 14: [0.52, 0.5], 15: [0.52, 0.35], 16: [0.56, 0.12],
  17: [0.66, 0.68], 18: [0.66, 0.5], 19: [0.66, 0.32],
  20: [0.78, 0.65], 21: [0.78, 0.5], 22: [0.78, 0.35],
  23: [0.8, 0.88], 24: [0.88, 0.62], 25: [0.9, 0.5], 26: [0.88, 0.38], 27: [0.8, 0.12],
}

/** A formation's 11 positions as dots on a small pitch (the lists that pick a formation). */
export function FormationMini({ positions, className }: { positions: number[]; className?: string }) {
  return (
    <svg viewBox="0 0 48 32" className={className ?? 'h-8 w-12'} aria-hidden>
      <rect x={0.5} y={0.5} width={47} height={31} rx={2} className="fill-emerald-700/80 stroke-emerald-900/40" />
      <line x1={24} y1={0.5} x2={24} y2={31.5} className="stroke-white/40" />
      {positions.map((code, i) => {
        const [d, s] = SPOT[code] ?? [0.5, 0.5]
        return <circle key={i} cx={2 + d * 44} cy={2 + s * 28} r={2} fill={positionColor(code)} />
      })}
    </svg>
  )
}
