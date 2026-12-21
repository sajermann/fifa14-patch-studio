import { useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { api } from '@/api/client'
import type { TournamentCalendar, TournamentError, TournamentDetail, TournamentFormat, TournamentPhase, TournamentRules, TournamentStage } from '@/api/types'
import { sameForm } from '@/components/common/edit'
import { hasMessage, useI18n, type MessageKey, type TFunction } from '@/i18n'
import { useStatus, useToken } from '@/state/queries'

export const FORMATS: TournamentFormat[] = ['league', 'cup', 'stages']
export const WEEKDAYS = [0, 1, 2, 3, 4, 5, 6]
/** The game has names for groups A to L (f14mod.tournaments.MAX_GROUPS). */
export const MAX_GROUPS = 12
/** The default model of cups: played in the middle of the week. */
export const CUP_MODEL = 'wed'

/** The ready-made ways of spreading the rounds over the week; `league` = only for a league (part of each round on the
 * day before). */
export const DAY_MODELS: { id: string; main: number; mid?: number; spread?: boolean }[] = [
  { id: 'sunWed', main: 0, mid: 3 },
  { id: 'satTue', main: 6, mid: 2 },
  { id: 'weekend', main: 0, spread: true },
  { id: 'weekendMid', main: 0, mid: 3, spread: true },
  { id: 'wed', main: 3 },
]

export const modelsFor = (format: TournamentFormat | undefined) => DAY_MODELS.filter((m) => !m.spread || format === 'league')

/** The model the calendar follows, or 'custom'. */
export const modelOf = (c: TournamentCalendar) =>
  DAY_MODELS.find((m) => m.main === (c.main ?? 0) && m.mid === c.mid && !!m.spread === !!c.spread)?.id ?? 'custom'

/** The object without its empty values (what the backend keeps has none, so the form compares equal to what is saved). */
export function tidy<T extends object>(value: T): T {
  return Object.fromEntries(Object.entries(value).filter(([, v]) => v !== undefined && v !== null && !(Array.isArray(v) && !v.length))) as T
}

/** How many teams enter each phase (the first gets `teams`), as the backend counts them. */
export function teamsOfStages(stages: TournamentStage[], teams: number) {
  const out: number[] = []
  let n = teams
  for (const s of stages) {
    out.push(n)
    n = s.kind === 'groups' ? (s.sizes?.length ?? 0) * (s.qualify ?? 0) : 1
  }
  return out
}

/** n teams in groups as even as they can be, the bigger ones first. */
export const evenGroups = (n: number, groups: number) => Array.from({ length: groups }, (_, i) => Math.floor(n / groups) + (i < n % groups ? 1 : 0))

/** Why a tournament cannot be made, in the interface language. */
export function errorText(t: TFunction, error: TournamentError) {
  const key = `issue.tournament_${error.code}`
  return hasMessage(key) ? t(key as MessageKey, { detail: error.detail }) : error.code
}

const ROUNDS: Record<number, MessageKey> = { 2: 'tournament.round.final', 4: 'tournament.round.semi', 8: 'tournament.round.quarter', 16: 'tournament.round.r16', 32: 'tournament.round.r32' }

/** The names of the phases of a plan ("Round 1", "Semifinals"). */
export function phaseNames(t: TFunction, phases: TournamentPhase[]) {
  let round = 0
  return phases.map((p, i) => {
    if (p.kind === 'league') return t('tournament.round.league')
    if (p.kind === 'third') return t('tournament.round.third')
    if (p.kind === 'groups') return t(i === phases.length - 1 ? 'tournament.round.lastGroup' : i ? 'tournament.round.groups2' : 'tournament.round.groups')
    round += 1
    const name = p.early ? undefined : ROUNDS[p.teams]
    return name ? t(name) : t('tournament.round.number', { number: round })
  })
}

export const addDays = (iso: string, days: number) => new Date(Date.parse(`${iso}T00:00:00Z`) + days * 86_400_000).toISOString().slice(0, 10)

/** A day (YYYY-MM-DD) in the interface language, with its weekday. */
export function useDayText() {
  const { lang } = useI18n()
  return (iso?: string | null, weekday = true) => {
    if (!iso) return ''
    const date = new Date(`${iso}T12:00:00`)
    return Number.isNaN(date.getTime()) ? iso : date.toLocaleDateString(lang, { day: '2-digit', month: '2-digit', year: 'numeric', ...(weekday ? { weekday: 'short' as const } : {}) })
  }
}

/** The name of a weekday (0 = Sunday) in the interface language. */
export function useWeekday() {
  const { lang } = useI18n()
  return (day: number) => {
    const name = new Date(2023, 0, 1 + day, 12).toLocaleDateString(lang, { weekday: 'long' })
    return name.charAt(0).toUpperCase() + name.slice(1)
  }
}

/** What a tournament can be made of, for the New tournament dialog (asked only when it opens; a tournament's own page
 * gets it with its detail). */
export function useTournamentOptions(open: boolean) {
  const token = useToken()
  const lang = useStatus().data?.names_language
  return useQuery({ queryKey: ['tournaments', 'options', token, lang], queryFn: api.tournamentOptions, enabled: !!token && open })
}

/** What the rules on the screen give today: the saved ones' comes with the tournament (`saved`), changed ones are asked a
 * moment after they stop changing. */
export function useTournamentPreview(id: number, rules: TournamentRules | null, saved: TournamentDetail | undefined) {
  const token = useToken()
  const text = rules ? JSON.stringify(rules) : ''
  const [asked, setAsked] = useState(text)
  useEffect(() => {
    const timer = setTimeout(() => setAsked(text), 250)
    return () => clearTimeout(timer)
  }, [text])
  const known = !!saved && !!rules && sameForm(rules, tidy(saved.saved))
  const query = useQuery({
    queryKey: ['tournament-preview', token, id, asked],
    queryFn: () => api.previewTournament(id, JSON.parse(asked) as TournamentRules),
    enabled: !!token && !known && !!asked && asked === text,
    placeholderData: (previous) => previous ?? saved?.preview,
  })
  return known ? { data: saved?.preview, busy: false } : { data: query.data, busy: query.isFetching || asked !== text }
}
