import type { SquadRow } from '@/api/types'
import { BENCH } from './pending'

// the role each position code plays (the game's positions table): goalkeeper, centre back, right / left back, holding,
// central, right / left wide, attacking midfielder, striker
const ROLE: Record<number, string> = {
  0: 'GK',
  1: 'CB', 4: 'CB', 5: 'CB', 6: 'CB',
  2: 'RB', 3: 'RB',
  7: 'LB', 8: 'LB',
  9: 'DM', 10: 'DM', 11: 'DM',
  13: 'CM', 14: 'CM', 15: 'CM',
  12: 'RW', 23: 'RW',
  16: 'LW', 27: 'LW',
  17: 'AM', 18: 'AM', 19: 'AM',
  20: 'ST', 21: 'ST', 22: 'ST', 24: 'ST', 25: 'ST', 26: 'ST',
}

// the roles a player of a role also plays well (one step away on the pitch)
const NEAR: Record<string, string[]> = {
  CB: ['DM', 'RB', 'LB'],
  RB: ['LB', 'CB', 'RW'],
  LB: ['RB', 'CB', 'LW'],
  DM: ['CM', 'CB'],
  CM: ['DM', 'AM'],
  RW: ['LW', 'AM', 'RB'],
  LW: ['RW', 'AM', 'LB'],
  AM: ['CM', 'ST', 'RW', 'LW'],
  ST: ['AM', 'RW', 'LW'],
}

/** How badly a player of `position` fits a slot of `slot`: 0 his own position, 1 the same role, 2 a near one, 3 any
 * other outfield one, 9 a goalkeeper out of goal or an outfield player in it. */
export function fitOf(position: number | null | undefined, slot: number) {
  if (position == null) return 3
  if (position === slot) return 0
  const a = ROLE[position]
  const b = ROLE[slot]
  if ((a === 'GK') !== (b === 'GK')) return 9
  if (a === b) return 1
  return NEAR[a]?.includes(b) ? 2 : 3
}

/** The best starting eleven for a formation (`slots`, its 11 position codes): each slot takes the player who fits it
 * best, the higher overall first; only the players in `candidates` play. A starter left out takes the place of one who
 * came in (the bench by default); the others keep theirs. */
export function autoLineup(
  rows: SquadRow[],
  slots: number[],
  candidates: Set<number>,
  infoOf: (player: number) => { position: number | null; overall: number | null } | undefined,
): SquadRow[] {
  const pairs: { slot: number; player: number; fit: number; overall: number }[] = []
  for (const r of rows) {
    if (!candidates.has(r.player)) continue
    const p = infoOf(r.player)
    for (const slot of slots) pairs.push({ slot, player: r.player, fit: fitOf(p?.position, slot), overall: p?.overall ?? 0 })
  }
  pairs.sort((a, b) => a.fit - b.fit || b.overall - a.overall)
  const chosen = new Map<number, number>() // player -> slot
  const taken = new Set<number>()
  for (const p of pairs) {
    if (taken.has(p.slot) || chosen.has(p.player)) continue
    chosen.set(p.player, p.slot)
    taken.add(p.slot)
  }
  // a starter left out takes the place (bench or out of the squad) of one who came in from there, the bench first and
  // the higher overall first: the bench keeps its size
  const freed = rows.filter((r) => chosen.has(r.player) && r.slot >= BENCH).map((r) => r.slot).sort((a, b) => a - b)
  const dropped = rows
    .filter((r) => r.slot < BENCH && !chosen.has(r.player))
    .sort((a, b) => (infoOf(b.player)?.overall ?? 0) - (infoOf(a.player)?.overall ?? 0))
  const place = new Map(dropped.map((r, i) => [r.player, freed[i] ?? BENCH]))
  return rows.map((r) => {
    const slot = chosen.get(r.player) ?? place.get(r.player)
    return slot !== undefined ? { ...r, slot } : r
  })
}
