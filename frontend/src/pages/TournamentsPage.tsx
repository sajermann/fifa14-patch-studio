import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Plus, SlidersHorizontal } from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api } from '@/api/client'
import type { TournamentRow, TournamentRules } from '@/api/types'
import { DateCells, DateHeads } from '@/components/common/dates'
import { OriginalBadge } from '@/components/common/detail'
import { EntityIssues } from '@/components/common/form'
import { HiddenByProjectBadge, HideButton, OutOfPatchBadge, useHide } from '@/components/common/HideButton'
import { TrophyImage } from '@/components/common/pictures'
import { BulkActions, RowCheckbox, SelectAllCheckbox, SelectAllDialog, useListSelection } from '@/components/common/selection'
import { NewTournamentDialog } from '@/components/tournament/NewTournamentDialog'
import { useDayText, useTournaments } from '@/components/tournament/rules'
import { TournamentSettingsDialog } from '@/components/tournament/TournamentSettingsDialog'
import { Button } from '@/components/ui/button'
import { TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { hasMessage, useI18n, type MessageKey } from '@/i18n'
import { useFrom } from '@/lib/back'
import { FilterBar, FilterSelect, LIST_PAGE, ScrollTable, SearchInput, SortHead, useListState, useLocalSort } from '@/lib/list'
import { toast } from '@/lib/notify'
import { cn } from '@/lib/utils'

/** `new` = a league whose tournament is being created (the league page's button opens the dialog with it). */
const FILTERS = ['q', 'country', 'format', 'origin', 'status'] as const
const INTERNATIONAL = 'international'

const fold = (s: string) => s.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase()
/** In the patch: an original that stays, or one of the user's that can be made. */
const inPatch = (r: TournamentRow) => (r.is_new ? !r.hidden && !r.error : !r.out)

/** The tournaments of the Tournament Mode (laid out like the leagues list): the user's, then the game's, which are only
 * shown or hidden. */
export function TournamentsPage() {
  const { t } = useI18n()
  const qc = useQueryClient()
  const navigate = useNavigate()
  const from = useFrom({ key: 'nav.tournaments' })
  const day = useDayText()
  const list = useListState(FILTERS)
  const fromLeague = useListState(['league'] as const)
  const { data, isFetching } = useTournaments()
  const all = data?.items ?? []
  const { q, country, format, origin, status } = list.values
  const wanted = fold(q.trim())
  const formatName = (f: string | null) => (f && hasMessage(`tournament.format.${f}`) ? t(`tournament.format.${f}` as MessageKey) : '—')
  const countryName = (r: TournamentRow) => (r.country_id === null ? t('tournament.international') : (r.country ?? `#${r.country_id}`))
  const filtered = all.filter(
    (r) =>
      (!wanted || fold(`${r.name} ${r.id} ${countryName(r)}`).includes(wanted)) &&
      (!country || (country === INTERNATIONAL ? r.country_id === null : String(r.country_id) === country)) &&
      (!format || r.format === format) &&
      (!origin || (origin === 'project' ? r.is_new : !r.is_new)) &&
      (!status || (status === 'problem' ? !!r.error && !r.hidden : status === 'visible' ? inPatch(r) : !inPatch(r))),
  )
  const sorted = useLocalSort(filtered, {
    name: (r) => r.name,
    country: countryName,
    format: (r) => formatName(r.format),
    teams: (r) => r.teams,
    first: (r) => r.first,
    last: (r) => r.last,
    id: (r) => r.id,
    created_at: (r) => r.created_at,
    updated_at: (r) => r.updated_at,
  })
  const own = filtered.filter((r) => r.is_new).map((r) => r.id)
  const selection = useListSelection(own, own)
  const hide = useHide('tournament', ['tournaments', 'tournament'])
  const [creating, setCreating] = useState(false)
  const [settings, setSettings] = useState(false)
  const league = Number(fromLeague.values.league) || null
  const closeNew = () => {
    setCreating(false)
    if (league) fromLeague.update({ league: null })
  }
  const create = useMutation({
    mutationFn: (n: { name: string; rules: TournamentRules }) => api.createTournament({ names: { full: { '*': n.name } }, rules: n.rules }),
    onSuccess: (made) => {
      for (const k of ['tournaments', 'status']) void qc.invalidateQueries({ queryKey: [k] })
      setCreating(false)
      toast.success(t('tournament.created'))
      navigate(`/tournaments/${made.id}`, { state: { back: { to: '/tournaments', label: { key: 'nav.tournaments' } } } })
    },
    onError: (e: Error) => toast.error(e.message),
  })
  const countries = [...new Map(all.filter((r) => r.country_id !== null).map((r) => [r.country_id, countryName(r)])).entries()].sort((a, b) => a[1].localeCompare(b[1]))
  const over = !!data && data.competitions > data.max_competitions
  return (
    <div className={LIST_PAGE}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-2xl font-semibold">{t('tournaments.title')}</h1>
          <p className="text-sm text-muted-foreground">{t('tournaments.subtitle')}</p>
          {data && (
            <p className={cn('text-sm tabular-nums', over ? 'text-destructive' : 'text-muted-foreground')}>
              {t('tournaments.count', { count: data.competitions, max: data.max_competitions, year: data.settings.year })}
            </p>
          )}
        </div>
        <div className="flex flex-wrap gap-2">
          <Button variant="outline" size="sm" disabled={!data} onClick={() => setSettings(true)}>
            <SlidersHorizontal /> {t('tournaments.settings')}
          </Button>
          <Button size="sm" onClick={() => setCreating(true)}>
            <Plus /> {t('tournament.new')}
          </Button>
        </div>
      </div>
      <FilterBar active={list.active} onClear={list.clear} loading={isFetching}>
        <SearchInput value={q} onChange={(v) => list.update({ q: v })} placeholder={t('tournaments.search')} />
        <FilterSelect
          value={country}
          onChange={(v) => list.update({ country: v })}
          allLabel={t('filter.allCountries')}
          options={[{ value: INTERNATIONAL, label: t('tournament.international') }, ...countries.map(([id, name]) => ({ value: String(id), label: name }))]}
        />
        <FilterSelect
          value={format}
          onChange={(v) => list.update({ format: v })}
          allLabel={t('tournaments.formatAll')}
          options={['league', 'cup', 'stages', 'supercup', 'playoff'].map((f) => ({ value: f, label: formatName(f) }))}
        />
        <FilterSelect
          value={origin}
          onChange={(v) => list.update({ origin: v })}
          allLabel={t('list.originAll')}
          options={[
            { value: 'project', label: t('tournaments.originProject') },
            { value: 'original', label: t('list.originOriginal') },
          ]}
        />
        <FilterSelect
          value={status}
          onChange={(v) => list.update({ status: v })}
          allLabel={t('list.statusAll')}
          options={[
            { value: 'visible', label: t('list.statusInGame') },
            { value: 'hidden', label: t('tournaments.statusOut') },
            { value: 'problem', label: t('tournaments.statusProblem') },
          ]}
        />
        <BulkActions kind="tournament" selection={selection} invalidate={['tournaments', 'tournament']} />
      </FilterBar>
      <ScrollTable loading={isFetching} empty={!data}>
        <TableHeader>
          <TableRow>
            <TableHead className="w-8">
              <SelectAllCheckbox selection={selection} />
            </TableHead>
            <TableHead className="w-12" />
            <SortHead field="name" label={t('col.name')} state={sorted.state} />
            <SortHead field="country" label={t('col.country')} state={sorted.state} className="text-right" />
            <SortHead field="format" label={t('tournaments.colFormat')} state={sorted.state} />
            <SortHead field="teams" label={t('col.teams')} state={sorted.state} className="text-center" />
            <SortHead field="first" label={t('tournaments.colFirst')} state={sorted.state} />
            <SortHead field="last" label={t('tournaments.colLast')} state={sorted.state} />
            <SortHead field="id" label={t('col.id')} state={sorted.state} className="text-center" />
            <DateHeads sort={sorted.state} />
            <TableHead className="w-28" />
            <TableHead className="w-16" />
          </TableRow>
        </TableHeader>
        <TableBody>
          {sorted.rows.map((r) => (
            <TableRow key={r.id} className={r.is_new ? undefined : 'text-muted-foreground'}>
              <TableCell>{r.is_new && <RowCheckbox selection={selection} value={r.id} />}</TableCell>
              <TableCell>
                <TrophyImage id={r.is_new ? r.id : r.trophy} version={r.own_trophy ?? r.trophy} gameOnly={!r.is_new} className="size-8" />
              </TableCell>
              <TableCell data-grow>
                {r.is_new ? (
                  <Link to={`/tournaments/${r.id}`} state={from.state} className={cn('font-medium underline-offset-4 hover:underline', r.hidden ? 'text-muted-foreground' : 'text-foreground')}>
                    {r.name}
                  </Link>
                ) : (
                  <>
                    <span className="font-medium">{r.name}</span> <OriginalBadge />
                  </>
                )}
                {r.hidden && (r.is_new ? <OutOfPatchBadge /> : <HiddenByProjectBadge label={t('tournaments.hiddenByProject')} />)}
                {!r.hidden && r.out && <HiddenByProjectBadge label={t('tournaments.leavesPatch')} />}
              </TableCell>
              <TableCell className="text-right">{countryName(r)}</TableCell>
              <TableCell>{formatName(r.format)}</TableCell>
              <TableCell className="text-center tabular-nums">{r.teams ?? '—'}</TableCell>
              <TableCell className="tabular-nums">{day(r.first, false) || '—'}</TableCell>
              <TableCell className="tabular-nums">{day(r.last, false) || '—'}</TableCell>
              <TableCell className="text-center text-muted-foreground tabular-nums">{r.id}</TableCell>
              <DateCells entry={r} />
              <TableCell>
                <HideButton
                  hidden={r.hidden}
                  disabled={hide.isPending && hide.variables?.id === r.id}
                  onToggle={() => hide.mutate({ id: r.id, hidden: !r.hidden })}
                  hideHint={t(r.is_new ? 'tournaments.hideHint' : 'tournaments.originalHideHint')}
                  showHint={t(r.is_new ? 'tournaments.showHint' : 'tournaments.originalShowHint')}
                />
              </TableCell>
              <TableCell>
                <EntityIssues kind="tournament" id={r.id} />
              </TableCell>
            </TableRow>
          ))}
          {data && sorted.rows.length === 0 && (
            <TableRow>
              <TableCell colSpan={13} className="py-10 text-center text-muted-foreground">
                {t('list.empty')}
              </TableCell>
            </TableRow>
          )}
        </TableBody>
      </ScrollTable>
      <NewTournamentDialog open={creating || !!league} league={league} onOpenChange={(o) => (o ? setCreating(true) : closeNew())} pending={create.isPending} onCreate={(n) => create.mutate(n)} />
      <TournamentSettingsDialog open={settings} onOpenChange={setSettings} list={data} />
      <SelectAllDialog selection={selection} />
    </div>
  )
}
