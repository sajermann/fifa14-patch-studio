import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Loader2, Medal, Plus, RotateCcw, Trash2, UserMinus } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { usePickerList } from '@/lib/pickerList'
import { AdboardChoice, type PendingAdboard } from '@/components/adboard/AdboardChoice'
import { EntityIssues } from '@/components/common/form'
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog'
import { Button } from '@/components/ui/button'
import { toast } from '@/lib/notify'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { Switch } from '@/components/ui/switch'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { api } from '@/api/client'
import { EntryDates } from '@/components/common/dates'
import { FillScroll, OriginalBadge, OverallBadge, RawTable, Section } from '@/components/common/detail'
import { ALL, EditActions, FieldsEditor, LEAGUE_COUNTRIES, NamesGrid, RefPickerDialog, useEntityForm } from '@/components/common/edit'
import { GameHiddenBadge, HiddenByProjectBadge, HideButton, OutOfPatchBadge, usePendingHide } from '@/components/common/HideButton'
import { PickerDialog } from '@/components/common/PickerDialog'
import { BackButton, useBack, useFrom, useTabParam } from '@/lib/back'
import { cn } from '@/lib/utils'
import { CountryFlag, Crest, LeagueImage, readPicture, ZoomDialog } from '@/components/common/pictures'
import { LoadingBlock } from '@/components/layout/LoadingBlock'
import { useI18n } from '@/i18n'
import { useOptions, useStatus, useToken } from '@/state/queries'
import { useTournaments } from '@/components/tournament/rules'
import { useConfederationName } from './CountriesPage'
import { ExportButton } from '@/components/common/ShareExport'
import { LeaguePictures, type LeagueSlot, type PendingPicture, type PendingPictures } from '@/components/league/LeaguePictures'

const TABS = ['data', 'images', 'countries', 'teams', 'adboard', 'raw'] as const
const DATA_COLUMNS = 'grid-cols-[minmax(0,210px)] sm:grid-cols-[minmax(9rem,15rem)_minmax(0,210px)]'
const DATA_ROW = `grid items-center gap-1 sm:gap-3 ${DATA_COLUMNS}`
/** The league's teams shown on the page (a league can have more: the rest is counted). */
const SHOWN_TEAMS = 100

/** Dialog: every team not in the league, with a search; the team stays in its other leagues and also plays in
 * this one (the Street Studio's Add team). */
export function AddTeamDialog({ open, onOpenChange, chosen, onPick, title, description }: { title?: string; description?: string; open: boolean; onOpenChange: (o: boolean) => void; chosen: number[]; onPick: (id: number) => void }) {
  const { t } = useI18n()
  const list = usePickerList({
    kind: 'teams',
    fetcher: api.teams,
    params: { sort: 'name' },
    open
  })
  const { created, game } = list
  const toItem = (tm: (typeof game)[number]) => ({ key: tm.id, disabled: chosen.includes(tm.id), icon: <Crest id={tm.id} size={64} available={tm.has_crest} className="size-8" />, title: tm.name, subtitle: tm.league ?? '—' })
  return (
    <PickerDialog
      open={open}
      onOpenChange={(o) => {
        onOpenChange(o)
        if (!o) list.reset()
      }}
      title={title ?? t('league.addTeamTitle')}
      description={description ?? t('league.addTeamDescription')}
      placeholder={t('teams.search')}
      query={list.query}
      onQuery={list.onQuery}
      loading={list.loading}
      paged={list.paged}
      groups={[
        { label: t('teams.newTeams'), items: created.map(toItem) },
        { label: t('teams.originalTeams'), items: game.map(toItem) },
      ]}
      empty={t('league.noTeamsFound')}
      onPick={onPick}
    />
  )
}

const sameSet = (a: number[], b: number[]) => a.length === b.length && [...a].sort((x, y) => x - y).every((v, i) => v === [...b].sort((x, y) => x - y)[i])
const sameList = (a: number[], b: number[]) => a.length === b.length && a.every((v, i) => v === b[i])

export function LeaguePage() {
  const { t } = useI18n()
  const confederation = useConfederationName()
  const id = Number(useParams().id)
  const token = useToken()
  const navigate = useNavigate()
  const qc = useQueryClient()
  const lang = useStatus().data?.names_language ?? 'eng_us'
  const queryKey = ['league', token, lang, id]
  const { data, isLoading } = useQuery({ queryKey, queryFn: () => api.league(id), enabled: !!token })
  const tabs = useTabParam(TABS[0])
  const back = useBack({ to: '/leagues', label: { key: 'nav.leagues' } })
  const from = useFrom(data?.name ?? { key: 'nav.leagues' })
  // the user's league tournament with this league's teams, when there is one
  const tournament = useTournaments().data?.items.find((r) => r.is_new && r.format === 'league' && r.leagues.length === 1 && r.leagues[0] === id)
  const [picking, setPicking] = useState(false)
  const [pickingCountry, setPickingCountry] = useState(false)
  const nations = useOptions().data?.nations ?? []
  const [deleting, setDeleting] = useState(false)
  // the pictures chosen (or removed) but not saved yet: Save sends them with the rest of the form
  const [pendingPictures, setPendingPictures] = useState<PendingPictures>({})
  // the team list being edited (null = the saved one); Save sends it with the rest of the form
  const [pendingTeams, setPendingTeams] = useState<{ ids: number[]; hidden: number[] } | null>(null)
  const [pendingAdboard, setPendingAdboard] = useState<PendingAdboard>(null)
  const pendingLogo = pendingPictures.logo
  const pendingUrl = pendingLogo && pendingLogo !== 'remove' ? pendingLogo.url : null
  // Keep the logo preview usable in the header while other picture slots are edited.
  const previewUrls = useRef<string[]>([])
  useEffect(() => {
    const current = Object.values(pendingPictures).flatMap((p) => (p && p !== 'remove' ? [p.url] : []))
    for (const url of previewUrls.current) if (!current.includes(url)) URL.revokeObjectURL(url)
    previewUrls.current = current
  }, [pendingPictures])
  useEffect(() => () => previewUrls.current.forEach((url) => URL.revokeObjectURL(url)), [])
  const setPicture = (slot: LeagueSlot, change: PendingPicture | null) =>
    setPendingPictures((current) => {
      const next = { ...current }
      if (change === null) delete next[slot]
      else next[slot] = change
      return next
    })
  const hide = usePendingHide(data?.hidden)
  const clearPending = () => {
    setPendingPictures({})
    setPendingTeams(null)
    setPendingAdboard(null)
    hide.clear()
  }
  const entity = useEntityForm({
    kind: 'league',
    data,
    queryKey,
    invalidate: ['leagues', 'teams', 'team', 'options', 'country', 'countries'],
    save: async (f) => {
      let saved = await api.saveLeague(id, f.names, f.fields)
      for (const [slot, change] of Object.entries(pendingPictures)) {
        if (change === 'remove') saved = await api.removeLeaguePicture(id, slot)
        else if (change) saved = await api.uploadLeaguePicture(id, slot, change.data)
      }
      if (pendingTeams) {
        // the game's teams again: the league goes back to following the game
        saved =
          !saved.is_new && pendingTeams.hidden.length === 0 && sameSet(pendingTeams.ids, saved.game_team_ids)
            ? await api.resetLeagueTeams(id)
            : await api.saveLeagueTeams(id, pendingTeams.ids, pendingTeams.hidden)
      }
      if (pendingAdboard !== null) saved = await api.setLeagueAdboard(id, pendingAdboard === 'none' ? null : pendingAdboard)
      if (hide.pending !== null) saved = await api.setLeagueHidden(id, hide.pending)
      clearPending()
      return saved
    },
    reset: () => {
      clearPending()
      return api.resetLeague(id)
    },
    extraDirty: Object.keys(pendingPictures).length > 0 || pendingTeams !== null || pendingAdboard !== null || hide.pending !== null,
    onDiscard: clearPending,
    // a created league has no name of the game: its "All" name is required (an original one keeps the game's)
    invalid: (f) => !!data?.is_new && !f.names.full?.[ALL]?.trim(),
  })
  const teamIds = pendingTeams?.ids ?? data?.team_ids ?? []
  const hiddenTeamIds = pendingTeams?.hidden ?? data?.hidden_team_ids ?? []
  const shownIds = teamIds.slice(0, SHOWN_TEAMS)
  const teamRows = useQuery({
    queryKey: ['teams', token, lang, 'ids', shownIds.join(',')],
    queryFn: () => api.teams({ ids: shownIds.join(','), size: SHOWN_TEAMS, sort: 'name' }),
    enabled: !!token && shownIds.length > 0,
    placeholderData: (previous) => previous,
  })
  const rowsById = new Map((teamRows.data?.items ?? []).map((r) => [r.id, r]))
  const setTeams = (ids: number[], hidden: number[] = hiddenTeamIds) => {
    const kept = hidden.filter((x) => ids.includes(x))
    setPendingTeams(data && sameList(ids, data.team_ids) && sameSet(kept, data.hidden_team_ids) ? null : { ids, hidden: kept })
  }
  // the league's countries: its own first (countryid), then the ones it also shows in (extra_countries)
  const pickField = (name: string) => (entity.form.fields[name] === undefined ? data?.values[name] : entity.form.fields[name])
  const ownValue = pickField(LEAGUE_COUNTRIES.own)
  const ownId = typeof ownValue === 'number' && ownValue > 0 ? ownValue : null
  const extraIds = pickField(LEAGUE_COUNTRIES.extra)
  const countryIds = [...(ownId !== null ? [ownId] : []), ...(Array.isArray(extraIds) ? (extraIds as number[]) : [])]
  const hiddenValue = pickField(LEAGUE_COUNTRIES.hidden)
  const hiddenCountryIds = Array.isArray(hiddenValue) ? (hiddenValue as number[]) : []
  const setCountries = (ids: number[]) => {
    entity.setField(LEAGUE_COUNTRIES.own, ids[0] ?? 0)
    entity.setField(LEAGUE_COUNTRIES.extra, ids.slice(1))
    // a country the league left is no longer "out of the patch" there
    if (hiddenCountryIds.some((x) => !ids.includes(x))) entity.setField(LEAGUE_COUNTRIES.hidden, hiddenCountryIds.filter((x) => ids.includes(x)))
  }
  /** The league shown or left out of the patch in this country only (it stays in the country in the app). */
  const setShownIn = (cid: number, shown: boolean) =>
    entity.setField(LEAGUE_COUNTRIES.hidden, shown ? hiddenCountryIds.filter((x) => x !== cid) : [...hiddenCountryIds, cid])
  const countryRows = useQuery({
    queryKey: ['countries', token, lang, 'ids', countryIds.join(',')],
    queryFn: () => api.countries({ ids: countryIds.join(','), size: 100 }),
    enabled: !!token && countryIds.length > 0,
    placeholderData: (previous) => previous,
  })
  const countriesById = new Map((countryRows.data?.items ?? []).map((r) => [r.id, r]))
  /** A picture chosen for one slot: shown as it goes to the game (the backend's preview), saved with Save. */
  const pickPicture = async (slot: LeagueSlot, file: File) => {
    const picture = await readPicture(file)
    setPicture(slot, { data: picture, url: URL.createObjectURL(await api.leagueLogoPreview(picture, 512, slot)) })
  }
  const remove = useMutation({
    mutationFn: () => api.deleteLeague(id),
    onSuccess: () => {
      for (const k of ['leagues', 'country', 'countries', 'teams', 'options', 'status']) void qc.invalidateQueries({ queryKey: [k] })
      toast.success(t('league.deleted'))
      navigate(back.to, { state: back.state })
    },
    onError: (e: Error) => {
      setDeleting(false)
      toast.error(e.message)
    },
  })
  if (isLoading || !data) return <LoadingBlock />
  const logo = (size: number, className: string) =>
    pendingUrl ? (
      <ZoomDialog src={pendingUrl} alt={data.name} trigger={<img src={pendingUrl} alt="" className={cn('object-contain', className)} />} />
    ) : (
      <LeagueImage
        id={data.id}
        size={size}
        gameOnly={pendingLogo === 'remove'}
        version={pendingLogo === 'remove' ? null : data.own_logo}
        available={pendingLogo === 'remove' ? data.game_has_logo : data.has_logo || data.is_new}
        alt={data.name}
        zoom
        className={className}
      />
    )
  const gameTeams = !data.is_new && !sameSet(teamIds, data.game_team_ids)
  const adboardCount = pendingAdboard !== 'none' && (pendingAdboard ?? data.adboard_id) !== null ? 1 : 0
  const fillAdboard = tabs.value === 'adboard'
  return (
    <div className={fillAdboard ? 'flex h-full min-h-[32rem] flex-col gap-4' : 'space-y-4'}>
      <BackButton back={back} />
      <div className="flex flex-wrap justify-between gap-x-4 gap-y-3">
        <div className="flex min-w-0 flex-wrap items-center gap-3">
          {logo(128, 'size-20 shrink-0')}
          {/* the name with its details and badges on one line, the dates under it */}
          <div className="min-w-0">
            <div className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1">
              <h1 className="min-w-0 text-2xl font-semibold break-words">{data.name}</h1>
              <span className="shrink-0 text-sm text-muted-foreground tabular-nums">
                {[data.country, data.level !== null ? t('leagues.level', { level: data.level }) : null, `ID ${data.id}`].filter(Boolean).join(' · ')}
              </span>
              {!data.is_new && <OriginalBadge edited={data.edited} />}
              {data.game_hidden && <GameHiddenBadge />}
              {hide.hidden && <OutOfPatchBadge alert label={data.is_new ? undefined : t('leagues.hiddenByProject')} />}
              {!hide.hidden && data.hidden_by_countries && <HiddenByProjectBadge label={t('leagues.countryHidden')} />}
            </div>
            <EntryDates entry={data} />
          </div>
        </div>
        <div className="flex flex-col items-end justify-between">
          <div className="flex flex-wrap gap-2">
            <EditActions edited={data.edited && !data.is_new} entity={entity} />
            <ExportButton kind="league" id={id} dirty={entity.dirty} />
            {!data.game_hidden && (
              <Button variant="outline" size="sm" title={t(tournament ? 'tournament.ofLeagueHint' : 'tournament.createOfLeagueHint')} asChild>
                <Link to={tournament ? `/tournaments/${tournament.id}` : `/tournaments?league=${id}`} state={from.state}>
                  <Medal /> {t(tournament ? 'tournament.ofLeague' : 'tournament.createOfLeague')}
                </Link>
              </Button>
            )}
            {!data.game_hidden && (
              <HideButton
                variant="outline"
                hidden={hide.hidden}
                onToggle={hide.toggle}
                hideHint={t(data.is_new ? 'leagues.hideHint' : 'leagues.originalHideHint')}
                showHint={t(data.is_new ? 'leagues.showHint' : 'leagues.originalShowHint')}
              />
            )}
            {data.is_new && (
              <Button variant="outline" size="sm" onClick={() => setDeleting(true)}>
                <Trash2 /> {t('common.delete')}
              </Button>
            )}
          </div>
          <EntityIssues kind="league" id={id} />
        </div>
      </div>
      <p className="text-sm text-muted-foreground">{t('league.freeHint')}</p>
      <Tabs {...tabs} className={fillAdboard ? 'min-h-0 flex-1' : undefined}>
        <TabsList className="shrink-0">
          <TabsTrigger value="data">{t('team.tab.data')}</TabsTrigger>
          <TabsTrigger value="images">{t('tab.images')}</TabsTrigger>
          <TabsTrigger value="countries">
            {t('col.countries')} ({countryIds.length})
          </TabsTrigger>
          <TabsTrigger value="teams">
            {t('col.teams')} ({teamIds.length})
          </TabsTrigger>
          <TabsTrigger value="adboard">{t('tab.adboard')} ({adboardCount})</TabsTrigger>
          <TabsTrigger value="raw">{t('tab.raw')}</TabsTrigger>
        </TabsList>
        <TabsContent value="data" className="space-y-4">
          <FieldsEditor
            form={data}
            groups={['info']}
            skip={[LEAGUE_COUNTRIES.own, LEAGUE_COUNTRIES.extra]}
            fields={entity.form.fields}
            setField={entity.setField}
            columns=""
            title={() => t('league.dataTitle')}
            rowClassName={DATA_COLUMNS}
            afterFields={{
              info: <>
                <div className={DATA_ROW}>
                  <span>{t('col.country')}</span>
                  <span>
                    {ownId !== null ? (
                      <Link to={`/countries/${ownId}`} state={from.state} className="font-medium underline-offset-4 hover:underline focus-visible:underline">
                        {countriesById.get(ownId)?.name ?? nations.find((n) => n.id === ownId)?.name ?? (data.country_id === ownId ? data.country : null) ?? `#${ownId}`}
                      </Link>
                    ) : '—'}
                  </span>
                </div>
                <div className={DATA_ROW}>
                  <span>{t('col.teams')}</span>
                  <span className="tabular-nums">{teamIds.length}</span>
                </div>
              </>,
            }}
          />
          <NamesGrid
            kind="league"
            columns={['abbr', 'abbr15', 'full', 'trophy_abbr15', 'trophy'].filter((k) => data.name_keys.includes(k))}
            languages={data.languages}
            original={data.original_names}
            names={entity.form.names}
            setNames={entity.setNames}
            required={data.is_new ? ['full'] : []}
          />
        </TabsContent>
        <TabsContent value="images">
          <LeaguePictures
            id={id}
            isNew={data.is_new}
            saved={data.own_pictures ?? {}}
            game={data.game_pictures ?? []}
            pending={pendingPictures}
            onPick={pickPicture}
            onRemove={(slot) => setPicture(slot, 'remove')}
            onUndo={(slot) => setPicture(slot, null)}
          />
        </TabsContent>
        <TabsContent value="countries">
          <Section
            title={t('col.countries')}
            description={t('field.countries.hint')}
            action={
              <Button size="sm" onClick={() => setPickingCountry(true)}>
                <Plus /> {t('field.nationsAdd')}
              </Button>
            }
          >
            <FillScroll>
              <Table>
                <TableHeader className="sticky top-0 z-10 shadow-[0_1px_0_var(--border)] [&_th]:bg-card">
                  <TableRow>
                    <TableHead className="w-16" />
                    <TableHead>{t('col.name')}</TableHead>
                    <TableHead className="text-right">{t('col.confederation')}</TableHead>
                    <TableHead className="w-28 text-center">{t('col.leagues')}</TableHead>
                    <TableHead className="w-28 text-center">{t('col.id')}</TableHead>
                    <TableHead className="w-28 text-center">{t('roster.inPatch')}</TableHead>
                    <TableHead className="w-44" />
                    <TableHead className="w-32" />
                  </TableRow>
                </TableHeader>
                <TableBody className={countryRows.isFetching ? 'opacity-70' : undefined}>
                  {countryIds.length === 0 && (
                    <TableRow>
                      <TableCell colSpan={8} className="py-8 text-center text-muted-foreground">
                        {t('league.noCountries')}
                      </TableCell>
                    </TableRow>
                  )}
                  {countryIds.map((cid, i) => {
                    const c = countriesById.get(cid)
                    const name = c?.name ?? nations.find((n) => n.id === cid)?.name ?? `#${cid}`
                    const countryOut = !!c?.hidden || !!c?.game_hidden // out of the patch (or the game) everywhere
                    const hiddenHere = hiddenCountryIds.includes(cid)
                    return (
                    <TableRow key={cid}>
                      <TableCell>
                        <CountryFlag id={c?.flag_id ?? cid} size={64} version={c?.own_flag} alt={name} zoom className="h-5 w-8" />
                      </TableCell>
                      <TableCell>
                        <Link to={`/countries/${cid}`} state={from.state} className="font-medium underline-offset-4 hover:underline">
                          {name}
                        </Link>{' '}
                        {i === 0 && <span className="text-xs text-muted-foreground">({t('field.countries.own')})</span>}
                        {c?.game_hidden && <GameHiddenBadge country />}
                        {c?.hidden && <HiddenByProjectBadge label={t('countries.hiddenByProject')} />}
                        {!countryOut && hiddenHere && <OutOfPatchBadge label={t('country.outOfPatchHere')} />}
                      </TableCell>
                      <TableCell className="text-right">{c ? confederation(c.confederation) : '—'}</TableCell>
                      <TableCell className="text-center tabular-nums">{c?.league_count ?? '—'}</TableCell>
                      <TableCell className="text-center tabular-nums">{cid}</TableCell>
                      <TableCell className="text-center">
                        <Switch
                          checked={!countryOut && !hiddenHere}
                          disabled={countryOut}
                          title={countryOut ? t('league.countryOutOfPatch') : hiddenHere ? t('country.showInCountry') : t('country.hideInCountry')}
                          aria-label={hiddenHere ? t('country.showInCountry') : t('country.hideInCountry')}
                          onCheckedChange={(v) => setShownIn(cid, v)}
                        />
                      </TableCell>
                      <TableCell>
                        {i > 0 && (
                          <Button variant="ghost" size="sm" title={t('league.makeOwnCountryHint')} onClick={() => setCountries([cid, ...countryIds.filter((x) => x !== cid)])}>
                            {t('league.makeOwnCountry')}
                          </Button>
                        )}
                      </TableCell>
                      <TableCell>
                        <Button variant="ghost" size="sm" title={t('field.nationsRemove')} onClick={() => setCountries(countryIds.filter((x) => x !== cid))}>
                          <UserMinus /> {t('common.remove')}
                        </Button>
                      </TableCell>
                    </TableRow>
                    )
                  })}
                </TableBody>
              </Table>
            </FillScroll>
          </Section>
        </TabsContent>
        <TabsContent value="teams">
          <Section
            title={t('col.teams')}
            description={t('league.teamsHint')}
            action={
              <div className="flex flex-wrap gap-2">
                {gameTeams && (
                  <Button variant="outline" size="sm" onClick={() => setTeams([...data.game_team_ids], [])}>
                    <RotateCcw /> {t('league.teamsRestore')}
                  </Button>
                )}
                <Button size="sm" onClick={() => setPicking(true)}>
                  <Plus /> {t('league.addTeam')}
                </Button>
              </div>
            }
          >
            {teamIds.length > shownIds.length && <p className="mb-2 text-xs text-muted-foreground">{t('league.teamsShown', { shown: shownIds.length, total: teamIds.length })}</p>}
            <FillScroll>
              <Table>
                <TableHeader className="sticky top-0 z-10 shadow-[0_1px_0_var(--border)] [&_th]:bg-card">
                  <TableRow>
                    <TableHead className="w-12" />
                    <TableHead>{t('col.name')}</TableHead>
                    <TableHead className="w-28 text-center">{t('col.overall')}</TableHead>
                    <TableHead className="w-28 text-center">{t('col.players')}</TableHead>
                    <TableHead className="w-28 text-center">{t('col.kits')}</TableHead>
                    <TableHead className="w-28 text-center">{t('roster.inPatch')}</TableHead>
                    <TableHead className="w-32" />
                    <TableHead className="w-16" />
                  </TableRow>
                </TableHeader>
                <TableBody className={teamRows.isFetching ? 'opacity-70' : undefined}>
                  {teamIds.length === 0 && (
                    <TableRow>
                      <TableCell colSpan={8} className="py-8 text-center text-muted-foreground">
                        {t('league.noTeams')}
                      </TableCell>
                    </TableRow>
                  )}
                  {shownIds.map((tid) => {
                    const tm = rowsById.get(tid)
                    return (
                      <TableRow key={tid}>
                        <TableCell>
                          <Crest id={tid} size={64} available={tm?.has_crest} version={tm?.own_crest} alt={tm?.name ?? `#${tid}`} zoom className="size-8" />
                        </TableCell>
                        <TableCell>
                          <Link to={`/teams/${tid}`} state={from.state} className="font-medium underline-offset-4 hover:underline">
                            {tm?.name ?? `#${tid}`}
                          </Link>{' '}
                          {tm && !tm.is_new && <OriginalBadge edited={tm.edited} />}
                          {hiddenTeamIds.includes(tid) && <OutOfPatchBadge label={t('league.outOfPatchHere')} />}
                          {tm?.hidden && <HiddenByProjectBadge label={t('teams.hiddenByProject')} />}
                        </TableCell>
                        <TableCell className="text-center">
                          <OverallBadge value={tm?.overall ?? null} />
                        </TableCell>
                        <TableCell className="text-center tabular-nums">{tm?.player_count ?? '—'}</TableCell>
                        <TableCell className="text-center tabular-nums">{tm?.kit_count ?? '—'}</TableCell>
                        <TableCell className="text-center">
                          <Switch
                            checked={!hiddenTeamIds.includes(tid)}
                            title={hiddenTeamIds.includes(tid) ? t('league.showTeamHere') : t('league.hideTeamHere')}
                            onCheckedChange={(on) => setTeams(teamIds, on ? hiddenTeamIds.filter((x) => x !== tid) : [...hiddenTeamIds, tid])}
                          />
                        </TableCell>
                        <TableCell>
                          <Button variant="ghost" size="sm" title={t('league.removeTeam')} onClick={() => setTeams(teamIds.filter((x) => x !== tid))}>
                            <UserMinus /> {t('common.remove')}
                          </Button>
                        </TableCell>
                        <TableCell>
                          <EntityIssues kind="team" id={tid} />
                        </TableCell>
                      </TableRow>
                    )
                  })}
                </TableBody>
              </Table>
            </FillScroll>
          </Section>
        </TabsContent>
        <TabsContent value="adboard" className="flex min-h-0 flex-col">
          <AdboardChoice kind="league" saved={data.adboard_id} pending={pendingAdboard} onPending={setPendingAdboard} state={from.state} />
        </TabsContent>
        <TabsContent value="raw">
          <Section title={t('tab.raw')}>
            <RawTable raw={data.raw} />
          </Section>
        </TabsContent>
      </Tabs>
      <AddTeamDialog open={picking} onOpenChange={setPicking} chosen={teamIds} onPick={(tid) => setTeams([...teamIds, tid])} />
      <RefPickerDialog kind="nation" open={pickingCountry} onOpenChange={setPickingCountry} exclude={countryIds} title={t('field.nationsAdd')} onPick={(cid) => setCountries([...countryIds, cid])} />
      <AlertDialog open={deleting} onOpenChange={(o) => !remove.isPending && setDeleting(o)}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>{t('league.deleteTitle')}</AlertDialogTitle>
            <AlertDialogDescription>{t('league.deleteText')}</AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel disabled={remove.isPending}>{t('common.cancel')}</AlertDialogCancel>
            <AlertDialogAction variant="destructive" disabled={remove.isPending} onClick={(e) => (e.preventDefault(), remove.mutate())}>
              {remove.isPending ? <Loader2 className="animate-spin" /> : <Trash2 />} {t('common.delete')}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  )
}
