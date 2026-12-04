import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { ArrowDown, ArrowUp, ListPlus, Plus, Trash2, UserMinus } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '@/api/client'
import type { TournamentOptions, TournamentRules, TournamentTeams as TeamsRule } from '@/api/types'
import { FillScroll, OverallBadge, Section } from '@/components/common/detail'
import { PickerDialog } from '@/components/common/PickerDialog'
import { Crest, LeagueImage } from '@/components/common/pictures'
import { Choices } from '@/components/tournament/parts'
import { tidy } from '@/components/tournament/rules'
import { Button } from '@/components/ui/button'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { useI18n } from '@/i18n'
import { useFrom } from '@/lib/back'
import { toast } from '@/lib/notify'
import { AddTeamDialog } from '@/pages/LeaguePage'
import { useStatus, useToken } from '@/state/queries'

/** Teams asked at once (the longest page of the API). */
const PAGE = 100

const moved = (list: number[], at: number, by: number) => {
  const out = [...list]
  const [x] = out.splice(at, 1)
  out.splice(at + by, 0, x)
  return out
}

function Arrows({ at, count, onMove }: { at: number; count: number; onMove: (by: number) => void }) {
  const { t } = useI18n()
  return (
    <span className="inline-flex">
      <Button variant="ghost" size="icon-sm" disabled={at === 0} aria-label={t('tournament.moveUp')} title={t('tournament.moveUp')} onClick={() => onMove(-1)}>
        <ArrowUp />
      </Button>
      <Button variant="ghost" size="icon-sm" disabled={at === count - 1} aria-label={t('tournament.moveDown')} title={t('tournament.moveDown')} onClick={() => onMove(1)}>
        <ArrowDown />
      </Button>
    </span>
  )
}

/** A league picked in the dialog, by name, ID or country. */
function AddLeagueDialog({ open, onOpenChange, title, leagues, options, onPick }: { open: boolean; onOpenChange: (o: boolean) => void; title: string; leagues: TournamentOptions['leagues']; options: TournamentOptions | undefined; onPick: (id: number) => unknown }) {
  const { t } = useI18n()
  const [q, setQ] = useState('')
  const country = (ids: number[]) => ids.map((i) => options?.countries.find((c) => c.id === i)?.name ?? `#${i}`).join(', ')
  const fold = (s: string) => s.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase()
  const wanted = fold(q.trim())
  return (
    <PickerDialog
      open={open}
      onOpenChange={(o) => {
        onOpenChange(o)
        if (!o) setQ('')
      }}
      title={title}
      description={t('tournament.addLeagueHint')}
      placeholder={t('tournament.searchLeague')}
      query={q}
      onQuery={setQ}
      loading={!options}
      everyItem
      groups={[
        {
          label: t('col.leagues'),
          items: leagues
            .filter((l) => !wanted || fold(`${l.name} ${l.id} ${country(l.countries)}`).includes(wanted))
            .map((l) => ({ key: l.id, icon: <LeagueImage id={l.id} size={64} className="size-7 object-contain" />, title: l.name, subtitle: `${country(l.countries)} · ${t('tournament.teamsCount', { count: l.teams })}` })),
        },
      ]}
      empty={t('field.pick.empty')}
      onPick={onPick}
    />
  )
}

/** Where the teams come from: every league of the country, some leagues, or teams one by one. */
export function TournamentTeams({ rules, options, onChange }: { rules: TournamentRules; options: TournamentOptions | undefined; onChange: (v: TeamsRule) => void }) {
  const { t } = useI18n()
  const token = useToken()
  const lang = useStatus().data?.names_language
  const from = useFrom({ key: 'nav.tournaments' })
  const [adding, setAdding] = useState<'league' | 'team' | 'wholeLeague' | null>(null)
  const teams: TeamsRule = rules.teams ?? { mode: 'auto' }
  const set = (change: Partial<TeamsRule>) => onChange(tidy({ ...teams, ...change }))
  const all = options?.leagues ?? []
  const national = all.filter((l) => rules.country !== undefined && l.countries.includes(rules.country))
  const leagueIds = teams.mode === 'auto' ? national.map((l) => l.id) : (teams.leagues ?? [])
  const teamIds = teams.teams ?? []
  const rows = useQuery({
    queryKey: ['teams', token, lang, 'tournament', teamIds.join(',')],
    queryFn: async () => {
      const pages = []
      for (let i = 0; i < teamIds.length; i += PAGE) pages.push(await api.teams({ ids: teamIds.slice(i, i + PAGE).join(','), size: PAGE, sort: 'name' }))
      return pages.flatMap((p) => p.items)
    },
    enabled: !!token && teams.mode === 'teams' && teamIds.length > 0,
    placeholderData: keepPreviousData,
  })
  const byId = new Map((rows.data ?? []).map((r) => [r.id, r]))
  const addLeagueTeams = async (id: number) => {
    try {
      const league = await api.league(id)
      set({ teams: [...new Set([...teamIds, ...league.team_ids.filter((x) => !league.hidden_team_ids.includes(x))])] })
      setAdding(null)
    } catch (e) {
      toast.error((e as Error).message)
    }
  }
  return (
    <div className="space-y-4">
      <Section title={t('tournament.teamsFrom')} description={t('tournament.teamsFromHint')}>
        <Choices
          value={teams.mode}
          onChange={(mode) =>
            // the leagues shown until now are the start of the list to change
            set({ mode, ...(mode === 'leagues' && !teams.leagues?.length ? { leagues: national.map((l) => l.id) } : {}) })
          }
          options={[
            { value: 'auto', label: t('tournament.teams.auto'), hint: t('tournament.teams.autoHint'), disabled: rules.country === undefined },
            { value: 'leagues', label: t('tournament.teams.leagues'), hint: t('tournament.teams.leaguesHint') },
            { value: 'teams', label: t('tournament.teams.teams'), hint: t('tournament.teams.teamsHint') },
          ]}
        />
      </Section>
      {teams.mode === 'teams' ? (
        <Section
          title={`${t('col.teams')} (${teamIds.length})`}
          description={t('tournament.teamsOrderHint')}
          action={
            <div className="flex flex-wrap gap-2">
              {teamIds.length > 0 && (
                <Button variant="ghost" size="sm" onClick={() => set({ teams: [] })}>
                  <Trash2 /> {t('tournament.removeAll')}
                </Button>
              )}
              <Button variant="outline" size="sm" onClick={() => setAdding('wholeLeague')}>
                <ListPlus /> {t('tournament.addWholeLeague')}
              </Button>
              <Button size="sm" onClick={() => setAdding('team')}>
                <Plus /> {t('league.addTeam')}
              </Button>
            </div>
          }
        >
          <FillScroll>
            <Table>
              <TableHeader className="sticky top-0 z-10 shadow-[0_1px_0_var(--border)] [&_th]:bg-card">
                <TableRow>
                  <TableHead className="w-12 text-center">#</TableHead>
                  <TableHead className="w-12" />
                  <TableHead>{t('col.name')}</TableHead>
                  <TableHead>{t('col.league')}</TableHead>
                  <TableHead className="w-28 text-center">{t('col.overall')}</TableHead>
                  <TableHead className="w-20" />
                  <TableHead className="w-32" />
                </TableRow>
              </TableHeader>
              <TableBody className={rows.isFetching ? 'opacity-70' : undefined}>
                {teamIds.length === 0 && (
                  <TableRow>
                    <TableCell colSpan={7} className="py-8 text-center text-muted-foreground">
                      {t('tournament.noTeams')}
                    </TableCell>
                  </TableRow>
                )}
                {teamIds.map((id, i) => (
                  <TableRow key={id}>
                    <TableCell className="text-center text-muted-foreground tabular-nums">{i + 1}</TableCell>
                    <TableCell>
                      <Crest id={id} size={64} available={byId.get(id)?.has_crest} className="size-8" />
                    </TableCell>
                    <TableCell>
                      <Link to={`/teams/${id}`} state={from.state} className="font-medium underline-offset-4 hover:underline">
                        {byId.get(id)?.name ?? `#${id}`}
                      </Link>
                    </TableCell>
                    <TableCell className="text-muted-foreground">{byId.get(id)?.league ?? '—'}</TableCell>
                    <TableCell className="text-center">
                      <OverallBadge value={byId.get(id)?.overall ?? null} />
                    </TableCell>
                    <TableCell>
                      <Arrows at={i} count={teamIds.length} onMove={(by) => set({ teams: moved(teamIds, i, by) })} />
                    </TableCell>
                    <TableCell>
                      <Button variant="ghost" size="sm" onClick={() => set({ teams: teamIds.filter((x) => x !== id) })}>
                        <UserMinus /> {t('common.remove')}
                      </Button>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </FillScroll>
        </Section>
      ) : (
        <Section
          title={t('col.leagues')}
          description={t(teams.mode === 'auto' ? 'tournament.leaguesAutoHint' : 'tournament.leaguesOrderHint')}
          action={
            teams.mode === 'leagues' && (
              <Button size="sm" onClick={() => setAdding('league')}>
                <Plus /> {t('tournament.addLeague')}
              </Button>
            )
          }
        >
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead className="w-12" />
                <TableHead>{t('col.name')}</TableHead>
                <TableHead className="w-28 text-center">{t('col.level')}</TableHead>
                <TableHead className="w-28 text-center">{t('col.teams')}</TableHead>
                <TableHead className="w-20" />
                <TableHead className="w-32" />
              </TableRow>
            </TableHeader>
            <TableBody>
              {leagueIds.length === 0 && (
                <TableRow>
                  <TableCell colSpan={6} className="py-8 text-center text-muted-foreground">
                    {t(teams.mode === 'auto' ? 'tournament.noLeaguesAuto' : 'tournament.noLeagues')}
                  </TableCell>
                </TableRow>
              )}
              {leagueIds.map((id, i) => {
                const l = all.find((x) => x.id === id)
                return (
                  <TableRow key={id}>
                    <TableCell>
                      <LeagueImage id={id} size={64} className="size-8" />
                    </TableCell>
                    <TableCell>
                      <Link to={`/leagues/${id}`} state={from.state} className="font-medium underline-offset-4 hover:underline">
                        {l?.name ?? `#${id}`}
                      </Link>
                      {!l && options && <span className="ml-2 text-xs text-amber-600 dark:text-amber-500">{t('tournament.leagueNotShown')}</span>}
                    </TableCell>
                    <TableCell className="text-center tabular-nums">{l?.level ?? '—'}</TableCell>
                    <TableCell className="text-center tabular-nums">{l?.teams ?? '—'}</TableCell>
                    <TableCell>{teams.mode === 'leagues' && <Arrows at={i} count={leagueIds.length} onMove={(by) => set({ leagues: moved(leagueIds, i, by) })} />}</TableCell>
                    <TableCell>
                      {teams.mode === 'leagues' && (
                        <Button variant="ghost" size="sm" onClick={() => set({ leagues: leagueIds.filter((x) => x !== id) })}>
                          <UserMinus /> {t('common.remove')}
                        </Button>
                      )}
                    </TableCell>
                  </TableRow>
                )
              })}
            </TableBody>
          </Table>
        </Section>
      )}
      <AddTeamDialog title={t('league.addTeam')} description={t('tournament.addTeamHint')} open={adding === 'team'} onOpenChange={(o) => setAdding(o ? 'team' : null)} chosen={teamIds} onPick={(id) => set({ teams: [...teamIds, id] })} />
      <AddLeagueDialog
        open={adding === 'league'}
        onOpenChange={(o) => setAdding(o ? 'league' : null)}
        title={t('tournament.addLeague')}
        options={options}
        // the country's own ones first
        leagues={[...national, ...all.filter((l) => !national.includes(l))].filter((l) => !leagueIds.includes(l.id))}
        onPick={(id) => set({ leagues: [...leagueIds, id] })}
      />
      <AddLeagueDialog
        open={adding === 'wholeLeague'}
        onOpenChange={(o) => setAdding(o ? 'wholeLeague' : null)}
        title={t('tournament.addWholeLeague')}
        options={options}
        leagues={[...national, ...all.filter((l) => !national.includes(l))].filter((l) => l.teams > 0)}
        onPick={addLeagueTeams}
      />
    </div>
  )
}
