import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ChevronDown, Copy, Loader2, Trash2, Upload } from 'lucide-react'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { api } from '@/api/client'
import type { FieldValue, TournamentRules } from '@/api/types'
import { EntryDates } from '@/components/common/dates'
import { Section } from '@/components/common/detail'
import { ALL, EditActions, NamesGrid, useEntityForm } from '@/components/common/edit'
import { EntityIssues } from '@/components/common/form'
import { HideButton, OutOfPatchBadge, usePendingHide } from '@/components/common/HideButton'
import { PickerDialog } from '@/components/common/PickerDialog'
import { TrophyImage, readPicture } from '@/components/common/pictures'
import { LoadingBlock } from '@/components/layout/LoadingBlock'
import { Choice } from '@/components/tournament/parts'
import { tidy, useTournamentOptions, useTournamentPreview, useTournaments } from '@/components/tournament/rules'
import { TournamentCalendar } from '@/components/tournament/TournamentCalendar'
import { TournamentFormat } from '@/components/tournament/TournamentFormat'
import { TournamentSummary } from '@/components/tournament/TournamentSummary'
import { TournamentTeams } from '@/components/tournament/TournamentTeams'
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
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { useI18n, type MessageKey } from '@/i18n'
import { BackButton, useBack, useKeepBack, useTabParam } from '@/lib/back'
import { toast } from '@/lib/notify'
import { useStatus, useToken } from '@/state/queries'

const TABS = ['data', 'teams', 'format', 'calendar', 'trophy'] as const
const INTERNATIONAL = 'international'

/** A picture chosen and not saved yet (base64 + a local address to show it), or 'remove'. */
type PendingPicture = { data: string; url: string } | 'remove' | null

/** A trophy of the game picked in the dialog (its picture and its 3D model). */
function GameTrophyDialog({ open, onOpenChange, onPick }: { open: boolean; onOpenChange: (o: boolean) => void; onPick: (id: number) => void }) {
  const { t } = useI18n()
  const [q, setQ] = useState('')
  const { data, isLoading } = useTournaments()
  const wanted = q.trim().toLowerCase()
  // one line per trophy: some tournaments of the game share theirs
  const trophies = [...new Map((data?.items ?? []).filter((r) => !r.is_new).map((r) => [r.trophy, r])).values()]
  return (
    <PickerDialog
      open={open}
      onOpenChange={(o) => {
        onOpenChange(o)
        if (!o) setQ('')
      }}
      title={t('tournament.gameTrophy')}
      description={t('tournament.gameTrophyHint')}
      placeholder={t('tournaments.search')}
      query={q}
      onQuery={setQ}
      loading={isLoading}
      everyItem
      groups={[
        {
          label: t('tournament.gameTrophies'),
          items: trophies
            .filter((r) => !wanted || `${r.name} ${r.trophy}`.toLowerCase().includes(wanted))
            .map((r) => ({ key: r.trophy, icon: <TrophyImage id={r.trophy} gameOnly size={128} className="size-12" />, title: r.name, subtitle: r.country ?? t('tournament.international') })),
        },
      ]}
      empty={t('field.pick.empty')}
      actionLabel={t('field.pick.choose')}
      onPick={(id) => {
        onPick(id)
        onOpenChange(false)
      }}
    />
  )
}

/** A tournament of the user, laid out like the league page: names and country, teams, format, calendar and trophy. What
 * the rules give today shows beside the tabs that change it, before saving. */
export function TournamentPage() {
  const { t } = useI18n()
  const id = Number(useParams().id)
  const token = useToken()
  const navigate = useNavigate()
  const qc = useQueryClient()
  const lang = useStatus().data?.names_language ?? 'eng_us'
  const queryKey = ['tournament', token, lang, id]
  const { data, isLoading, error } = useQuery({ queryKey, queryFn: () => api.tournament(id), enabled: !!token })
  const options = useTournamentOptions().data
  const tabs = useTabParam(TABS[0])
  const back = useBack({ to: '/tournaments', label: { key: 'nav.tournaments' } })
  const keep = useKeepBack()
  const hide = usePendingHide(data?.hidden)
  const [pending, setPending] = useState<PendingPicture>(null)
  const [deleting, setDeleting] = useState(false)
  const [picking, setPicking] = useState(false)
  const input = useRef<HTMLInputElement>(null)
  const pendingUrl = pending && pending !== 'remove' ? pending.url : null
  useEffect(() => () => void (pendingUrl && URL.revokeObjectURL(pendingUrl)), [pendingUrl])
  const clearPending = () => {
    setPending(null)
    hide.clear()
  }
  const entity = useEntityForm({
    kind: 'tournament',
    data,
    queryKey,
    invalidate: ['tournaments'],
    save: async (f) => {
      let saved = await api.saveTournament(id, {
        names: f.names,
        rules: f.fields as TournamentRules,
        picture: pending && pending !== 'remove' ? pending.data : undefined,
        remove_picture: pending === 'remove',
      })
      if (hide.pending !== null) {
        await api.setTournamentHidden(id, hide.pending)
        saved = await api.tournament(id)
      }
      clearPending()
      return saved
    },
    reset: () => api.tournament(id), // only the game's items go back to the original
    extraDirty: pending !== null || hide.pending !== null,
    onDiscard: clearPending,
    invalid: (f) => !f.names.full?.[ALL]?.trim(),
  })
  const rules = tidy(entity.form.fields) as TournamentRules
  const preview = useTournamentPreview(id, data && rules.format ? rules : null)
  const change = (values: Partial<TournamentRules>) => {
    for (const [name, value] of Object.entries(values)) entity.setField(name, (value ?? null) as FieldValue)
  }
  const remove = useMutation({
    mutationFn: () => api.deleteTournament(id),
    onSuccess: () => {
      for (const k of ['tournaments', 'status']) void qc.invalidateQueries({ queryKey: [k] })
      toast.success(t('tournament.deleted'))
      navigate(back.to, { state: back.state })
    },
    onError: (e: Error) => {
      setDeleting(false)
      toast.error(e.message)
    },
  })
  const copy = useMutation({
    mutationFn: () => api.createTournament({ names: { full: { '*': t('tournament.copyName', { name: data?.name ?? '' }).slice(0, 60) } }, copy_of: id }),
    onSuccess: (made) => {
      for (const k of ['tournaments', 'status']) void qc.invalidateQueries({ queryKey: [k] })
      toast.success(t('tournament.copied'))
      navigate(`/tournaments/${made.id}`, keep)
    },
    onError: (e: Error) => toast.error(e.message),
  })
  if (isLoading) return <LoadingBlock />
  if (!data)
    return (
      <div className="space-y-2">
        <BackButton back={back} />
        <p className="text-muted-foreground">{error?.message ?? t('list.empty')}</p>
      </div>
    )
  const pick = async (file: File) => {
    try {
      setPending({ data: await readPicture(file), url: URL.createObjectURL(file) })
    } catch (e) {
      toast.error((e as Error).message)
    }
  }
  const hasOwn = pending === 'remove' ? false : !!pending || data.own_trophy !== null
  const gameTrophy = rules.trophy_from ?? options?.default_trophy ?? data.trophy
  const trophy = (size: number, className: string) =>
    pendingUrl ? <img src={pendingUrl} alt="" className={`object-contain ${className}`} /> : hasOwn ? <TrophyImage id={id} size={size} version={data.own_trophy} className={className} /> : <TrophyImage id={gameTrophy} size={size} gameOnly className={className} />
  const country = rules.country
  const listed = options?.countries ?? []
  const withSummary = (content: ReactNode) => (
    <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_20rem]">
      {content}
      <div className="lg:sticky lg:top-0">
        <TournamentSummary preview={preview.data} busy={preview.busy} />
      </div>
    </div>
  )
  return (
    <div className="space-y-4">
      <BackButton back={back} />
      <div className="flex flex-wrap justify-between gap-x-4 gap-y-3">
        <div className="flex min-w-0 flex-wrap items-center gap-3">
          {trophy(128, 'size-20 shrink-0')}
          <div className="min-w-0">
            <div className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1">
              <h1 className="min-w-0 text-2xl font-semibold break-words">{data.name}</h1>
              <span className="shrink-0 text-sm text-muted-foreground tabular-nums">
                {[data.country_id === null ? t('tournament.international') : data.country, data.format && t(`tournament.format.${data.format}` as MessageKey), `ID ${id}`].filter(Boolean).join(' · ')}
              </span>
              {hide.hidden && <OutOfPatchBadge alert />}
            </div>
            <EntryDates entry={data} />
          </div>
        </div>
        <div className="flex flex-col items-end justify-between">
          <div className="flex flex-wrap gap-2">
            <EditActions edited={false} entity={entity} />
            <Button variant="outline" size="sm" title={t('tournament.copyHint')} disabled={copy.isPending || entity.dirty} onClick={() => copy.mutate()}>
              {copy.isPending ? <Loader2 className="animate-spin" /> : <Copy />} {t('adboards.copy')}
            </Button>
            <HideButton variant="outline" hidden={hide.hidden} onToggle={hide.toggle} hideHint={t('tournaments.hideHint')} showHint={t('tournaments.showHint')} />
            <Button variant="outline" size="sm" onClick={() => setDeleting(true)}>
              <Trash2 /> {t('common.delete')}
            </Button>
          </div>
          <EntityIssues kind="tournament" id={id} />
        </div>
      </div>
      <Tabs {...tabs}>
        <TabsList>
          <TabsTrigger value="data">{t('team.tab.data')}</TabsTrigger>
          <TabsTrigger value="teams">
            {t('col.teams')} ({preview.data?.teams ?? data.teams})
          </TabsTrigger>
          <TabsTrigger value="format">{t('tournament.format')}</TabsTrigger>
          <TabsTrigger value="calendar">{t('tournament.calendar')}</TabsTrigger>
          <TabsTrigger value="trophy">{t('tournament.trophy')}</TabsTrigger>
        </TabsList>
        <TabsContent value="data" className="space-y-4">
          <Section title={t('col.country')} description={t('tournament.countryHint')}>
            <Choice
              label={t('col.country')}
              className="max-w-sm"
              hint={country === undefined ? t('tournament.internationalHint') : undefined}
              value={country === undefined ? INTERNATIONAL : String(country)}
              onChange={(v) => change({ country: v === INTERNATIONAL ? undefined : Number(v), ...(v === INTERNATIONAL && rules.teams?.mode === 'auto' ? { teams: { ...rules.teams, mode: 'leagues' } } : {}) })}
              options={[
                { value: INTERNATIONAL, label: t('tournament.international') },
                ...listed.map((c) => ({ value: String(c.id), label: c.name })),
                // the saved one, when the patch no longer lists it
                ...(country !== undefined && !listed.some((c) => c.id === country) ? [{ value: String(country), label: data.country_id === country && data.country ? data.country : `#${country}` }] : []),
              ]}
            />
          </Section>
          <NamesGrid
            kind="tournament"
            columns={['abbr15', 'full'].filter((k) => data.name_keys.includes(k))}
            languages={data.languages}
            original={data.original_names}
            names={entity.form.names}
            setNames={entity.setNames}
            required={['full']}
          />
        </TabsContent>
        <TabsContent value="teams">{withSummary(<TournamentTeams rules={rules} options={options} onChange={(teams) => change({ teams })} />)}</TabsContent>
        <TabsContent value="format">{withSummary(<TournamentFormat rules={rules} options={options} preview={preview.data} onChange={change} />)}</TabsContent>
        <TabsContent value="calendar">{withSummary(<TournamentCalendar rules={rules} year={data.year} preview={preview.data} onChange={(calendar) => change({ calendar })} />)}</TabsContent>
        <TabsContent value="trophy" className="grid items-start gap-4 lg:grid-cols-2">
          <Section title={t('tournament.trophyPicture')} description={t('tournament.trophyPictureHint')}>
            <div className="space-y-3">
              <div
                className="mx-auto flex size-64 cursor-pointer items-center justify-center rounded-md bg-muted/40 p-3"
                title={t('image.clickOrDrop')}
                onClick={() => input.current?.click()}
                onDragOver={(e) => e.preventDefault()}
                onDrop={(e) => {
                  e.preventDefault()
                  const f = e.dataTransfer.files[0]
                  if (f) void pick(f)
                }}
              >
                {trophy(256, 'size-56')}
              </div>
              <input
                ref={input}
                type="file"
                accept=".png,.jpg,.jpeg,.webp,.bmp,.dds"
                className="hidden"
                onChange={(e) => {
                  const file = e.target.files?.[0]
                  e.target.value = ''
                  if (file) void pick(file)
                }}
              />
              {pending && <p className="text-center text-xs text-amber-600 dark:text-amber-400">{t(pending === 'remove' ? 'adboards.pictureRemovePending' : 'adboards.picturePending')}</p>}
              <div className="flex justify-center gap-2">
                <Button variant="outline" size="sm" onClick={() => input.current?.click()}>
                  <Upload /> {t('tournament.trophyUpload')}
                </Button>
                {hasOwn && (
                  <Button variant="outline" size="sm" onClick={() => setPending(data.own_trophy !== null ? 'remove' : null)}>
                    <Trash2 /> {t('common.remove')}
                  </Button>
                )}
              </div>
            </div>
          </Section>
          <Section title={t('tournament.gameTrophy')} description={t('tournament.gameTrophyHint')}>
            <Button type="button" variant="outline" className="h-auto w-full justify-between font-normal" onClick={() => setPicking(true)}>
              <span className="flex min-w-0 items-center gap-3">
                <TrophyImage id={gameTrophy} gameOnly size={128} className="size-12" />
                <GameTrophyName id={gameTrophy} />
              </span>
              <ChevronDown className="opacity-50" />
            </Button>
          </Section>
        </TabsContent>
      </Tabs>
      <GameTrophyDialog open={picking} onOpenChange={setPicking} onPick={(v) => change({ trophy_from: v === options?.default_trophy ? undefined : v })} />
      <AlertDialog open={deleting} onOpenChange={(o) => !remove.isPending && setDeleting(o)}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>{t('tournament.deleteTitle')}</AlertDialogTitle>
            <AlertDialogDescription>{t('tournament.deleteText')}</AlertDialogDescription>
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

/** The tournament of the game a trophy is from. */
function GameTrophyName({ id }: { id: number }) {
  const { data } = useTournaments()
  return <span className="truncate">{data?.items.find((r) => !r.is_new && r.trophy === id)?.name ?? `#${id}`}</span>
}
