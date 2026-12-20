import { ChevronDown, CircleHelp, CornerUpLeft, CornerUpRight, Crown, Dices, Goal, Loader2, type LucideIcon, MoveUpRight, Plus, ScanFace, Target, UserMinus, Wand2 } from 'lucide-react'
import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { usePickerList } from '@/lib/pickerList'
import { ApiError, api } from '@/api/client'
import type { FieldValue, Formation, PlayerRow, SquadRow, TeamDetail } from '@/api/types'
import { OriginalBadge, OverallBadge, Section } from '@/components/common/detail'
import { EntityIssues } from '@/components/common/form'
import { OutOfPatchBadge } from '@/components/common/HideButton'
import { PickerDialog, type PickerItem } from '@/components/common/PickerDialog'
import { FormationMini } from '@/components/formation/FormationMini'
import { FormationPitch } from '@/components/formation/FormationPitch'
import { Photo } from '@/components/common/pictures'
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
import { Card, CardAction, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Switch } from '@/components/ui/switch'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'
import { useI18n, type MessageKey } from '@/i18n'
import { toast } from '@/lib/notify'
import { cn } from '@/lib/utils'
import { useOptions } from '@/state/queries'
import { autoLineup } from './autoLineup'
import { GENERATED_SQUAD, generatePlan } from './generatePlan'
import { BENCH, RESERVE } from './pending'

interface PlayerInfo {
  name: string
  overall: number | null
  position: number | null
  position_name: string | null
  has_photo: boolean
  has_face?: boolean // a real face: from a pack, another player's or the game's own
  is_new: boolean
  edited: boolean
  hidden?: boolean // out of the patch everywhere
}

const infoOf = (p: PlayerInfo): PlayerInfo => ({
  name: p.name,
  overall: p.overall,
  position: p.position,
  position_name: p.position_name,
  has_photo: p.has_photo,
  has_face: p.has_face,
  is_new: p.is_new,
  edited: p.edited,
  hidden: !!p.hidden,
})

/** A place of the lineup: a player (where he is now) or a starter's slot with nobody in it. */
interface Place {
  player?: number
  slot: number
}

/** The name as it fits under a dot of the pitch. */
const shortName = (name: string) => {
  if (name.length <= 14) return name
  const last = name.split(' ').pop() ?? name
  return last.length <= 14 ? last : `${name.slice(0, 13)}…`
}

const INTERACTIVE = 'a,button,input,[role=combobox],[role=switch],[role=checkbox]'

// captain and set-piece takers: one column of the table and one select of the card below (a database column each)
const ROLES: { column: string; label: MessageKey; icon: LucideIcon }[] = [
  { column: 'captainid', label: 'takers.captainRole', icon: Crown },
  { column: 'penaltytakerid', label: 'takers.penalty', icon: Target },
  { column: 'freekicktakerid', label: 'takers.freeKick', icon: Goal },
  { column: 'longkicktakerid', label: 'takers.longFreeKick', icon: MoveUpRight },
  { column: 'leftcornerkicktakerid', label: 'takers.leftCorner', icon: CornerUpLeft },
  { column: 'rightcornerkicktakerid', label: 'takers.rightCorner', icon: CornerUpRight },
]

/** Dialog: search every player of the game and add one to the squad (a player can be in several teams). */
function AddPlayerDialog({ open, onOpenChange, chosen, onPick }: { open: boolean; onOpenChange: (o: boolean) => void; chosen: number[]; onPick: (p: PlayerRow) => void }) {
  const { t } = useI18n()
  const [q, setQ] = useState('')
  const { created, game, loading } = usePickerList({
    kind: 'players',
    q,
    fetcher: api.players,
    params: { sort: 'overall' },
    open,
    keep: (p) => !chosen.includes(p.id),
  })
  const toItem = (p: PlayerRow): PickerItem<number> => ({
    key: p.id,
    icon: <Photo id={p.id} size={64} available={p.has_photo} className="size-8 rounded-full bg-muted object-cover" />,
    title: p.name,
    subtitle: [p.position_name, p.overall, p.team].filter((v) => v !== null && v !== undefined && v !== '').join(' · '),
  })
  return (
    <PickerDialog
      open={open}
      onOpenChange={onOpenChange}
      title={t('squad.addTitle')}
      description={t('squad.addDescription')}
      placeholder={t('players.search')}
      query={q}
      onQuery={setQ}
      loading={loading}
      groups={[
        { label: t('players.newPlayers'), items: created.map(toItem) },
        { label: t('players.originalPlayers'), items: game.map(toItem) },
      ]}
      empty={t('field.pick.empty')}
      onPick={(id) => {
        const p = [...created, ...game].find((x) => x.id === id)
        if (p) onPick(p)
      }}
    />
  )
}

/** The squad: formation (one of the game's 33, or one of the user's from the Formations
 * screen), one row per player (name with picture
 * and badges, number, position in the lineup = a starter's slot, the bench (28) or out of the squad (29), the captain
 * and takers he is, in the patch or not, remove) and, below, the card that picks the captain and each taker.
 * More than `max_squad` stay out of the patch. */
export function TeamSquad({
  team,
  rows,
  setRows,
  formation,
  setFormation,
  fields,
  setField,
  linkState,
}: {
  team: TeamDetail
  rows: SquadRow[]
  setRows: (rows: SquadRow[]) => void
  /** the chosen formation's id (one of the game's 33, or one of the user's) */
  formation: number | null
  setFormation: (formation: Formation) => void
  /** the captain and takers as edited (database column -> player id) */
  fields: Record<string, FieldValue>
  setField: (name: string, value: FieldValue) => void
  /** router state of the links to the players (the Back button of their page returns here) */
  linkState?: unknown
}) {
  const { t } = useI18n()
  const positions = useOptions().data?.positions ?? []
  const [adding, setAdding] = useState(false)
  const [pickingFormation, setPickingFormation] = useState(false)
  const [formationQuery, setFormationQuery] = useState('')
  const [added, setAdded] = useState<Record<number, PlayerInfo>>({})
  const info = useMemo(() => {
    const out: Record<number, PlayerInfo> = { ...added }
    for (const p of team.roster) out[p.id] = infoOf(p)
    return out
  }, [team.roster, added])
  // no formation saved (a team made from scratch, or one of a package whose database had none): the select shows
  // it unchosen (the team stays out of the patch until one is saved); the lineup is laid out by the formation its
  // starters fit, if any
  const current = team.formations.find((f) => f.id === formation)
  const starterSlots = rows.filter((r) => r.slot < BENCH).map((r) => r.slot).sort((a, b) => a - b).join()
  const laidOut = current ?? team.formations.find((f) => [...f.positions].sort((a, b) => a - b).join() === starterSlots)
  const slots = laidOut?.positions ?? []
  const posName = (code: number) => positions.find((p) => p.id === code)?.name ?? String(code)
  const starters = rows.filter((r) => r.slot < BENCH)
  const kept = rows.filter((r) => !r.hidden) // a player hidden in this team stays out of the patch
  const inPatch = Math.min(kept.length, team.max_squad)
  const order = (r: SquadRow) => (r.slot < BENCH ? slots.indexOf(r.slot) : r.slot * 100)
  const shown = [...rows].sort((a, b) => order(a) - order(b))
  const numbers = rows.map((r) => r.jersey).filter((n) => n !== null)
  const repeated = new Set(numbers.filter((n, i) => numbers.indexOf(n) !== i))
  // who the takers can be: players already in the saved squad and still in it (the game takes only those)
  const savedIds = new Set(team.roster.map((p) => p.id))
  const takerChoices = kept.filter((r) => savedIds.has(r.player))
  // a captain or taker who is not in this squad (a new team starts with the ones of the model team) counts as nobody
  const roleValue = (column: string) => {
    const edited = fields[column]
    const value = typeof edited === 'number' ? edited : (team.values[column] as number | null | undefined)
    return takerChoices.some((r) => r.player === value) ? value : undefined
  }
  // the pitch: a click picks a player or a slot, a second click (on the pitch or on the list) swaps the two places;
  // a row of the list can also be dragged onto the pitch or onto another row
  const [picked, setPicked] = useState<Place | null>(null)
  const [dragged, setDragged] = useState<Place | null>(null)
  const placeAt = (i: number): Place => ({ player: rows.find((r) => r.slot === slots[i])?.player, slot: slots[i] })
  const samePlace = (a: Place, b: Place) => (a.player !== undefined ? a.player === b.player : b.player === undefined && a.slot === b.slot)
  const swap = (a: Place, b: Place) => {
    if (samePlace(a, b)) return
    setRows(rows.map((r) => (r.player === a.player ? { ...r, slot: b.slot } : r.player === b.player ? { ...r, slot: a.slot } : r)))
  }
  const pick = (place: Place) => {
    if (!picked) return setPicked(place)
    if (!samePlace(picked, place)) swap(picked, place)
    setPicked(null)
  }
  const pickedRow = picked?.player !== undefined ? rows.find((r) => r.player === picked.player) : undefined
  const pickedSlot = pickedRow ? pickedRow.slot : picked?.slot
  const pitchColumns = useMemo(() => {
    const out: Record<string, number> = {}
    laidOut?.spots?.forEach(([depth, side], i) => {
      out[`offset${i}y`] = depth
      out[`offset${i}x`] = side
      out[`position${i}`] = laidOut.positions[i]
    })
    return out
  }, [laidOut])
  const occupants = slots.map((code) => rows.find((r) => r.slot === code))
  const autoPick = () => {
    const candidates = new Set(kept.slice(0, team.max_squad).map((r) => r.player))
    setRows(autoLineup(rows, slots, candidates, (id) => info[id]))
    setPicked(null)
    toast.success(t('squad.autoDone'))
  }
  const setSlot = (player: number, slot: number) =>
    setRows(rows.map((r) => (r.player === player ? { ...r, slot } : slot < BENCH && r.slot === slot ? { ...r, slot: BENCH } : r)))
  const changeFormation = (id: string) => {
    const next = team.formations.find((f) => String(f.id) === id)
    if (!next) return
    // each starter keeps his place in the lineup (the i-th slot of the old formation becomes the i-th of the new)
    setRows(rows.map((r) => (r.slot < BENCH && slots.includes(r.slot) ? { ...r, slot: next.positions[slots.indexOf(r.slot)] } : r)))
    setFormation(next)
  }
  const gameFormations = team.formations.filter((f) => !f.is_new)
  const projectFormations = team.formations.filter((f) => f.is_new)
  const positionsText = (f: Formation) => f.positions.slice(1).map(posName).join(' ')
  const fq = formationQuery.trim().toLowerCase()
  const formationItem = (f: Formation): PickerItem<number> => ({
    key: f.id,
    icon: <FormationMini positions={f.positions} />,
    title: f.name,
    subtitle: positionsText(f),
    disabled: f.id === current?.id,
  })
  const formationGroups = [
    { label: t('formations.groupNew'), items: projectFormations },
    { label: t('formations.groupOriginal'), items: gameFormations },
  ].map((g) => ({
    label: g.label,
    items: g.items
      .filter((f) => !fq || f.name.toLowerCase().includes(fq) || String(f.id).includes(fq) || positionsText(f).toLowerCase().includes(fq))
      .map(formationItem),
  }))
  const freeNumber = () => {
    for (let n = 1; n <= 99; n++) if (!numbers.includes(n)) return n
    return null
  }
  // where a player added now goes: a free position of the formation that suits him (his own, else the nearest one; a
  // goalkeeper only in goal), else the bench while it has places, else out of the squad
  const placeFor = (position: number | null, taken: SquadRow[]) => {
    const open = slots.filter((code) => !taken.some((r) => r.slot === code))
    const pos = position ?? 25
    const free = open.includes(pos)
      ? pos
      : pos === 0
        ? undefined
        : open.filter((code) => code !== 0).sort((a, b) => Math.abs(a - pos) - Math.abs(b - pos))[0]
    return free ?? (taken.filter((r) => r.slot === BENCH).length < 12 ? BENCH : RESERVE)
  }
  const [confirmingGenerate, setConfirmingGenerate] = useState(false)
  const [generating, setGenerating] = useState(false)
  // the positions the squad lacks, line by line, up to GENERATED_SQUAD players (the ones in the patch count)
  const plan = generatePlan(kept.map((r) => info[r.player]?.position), team.max_squad)
  const missing = plan.length
  const squadOf = Math.min(GENERATED_SQUAD, team.max_squad)
  // new random players for the free places: created in the project, put in the squad being edited (Save keeps them)
  const generatePlayers = async () => {
    setGenerating(true)
    try {
      const made = await api.generatePlayers(team.id, plan)
      const used = new Set(numbers)
      const free = Array.from({ length: 99 }, (_, i) => i + 1).filter((n) => !used.has(n))
      const next = [...rows]
      const infos: Record<number, PlayerInfo> = {}
      for (const p of made) {
        const at = Math.floor(Math.random() * free.length)
        const jersey = free.length ? free.splice(at, 1)[0] : null // a random free number, like the Street Studio
        next.push({ player: p.id, jersey, slot: placeFor(p.position, next) })
        infos[p.id] = infoOf({ name: p.name, overall: p.overall, position: p.position, position_name: p.position_name, has_photo: p.has_photo, is_new: true, edited: false })
      }
      setAdded((a) => ({ ...a, ...infos }))
      setRows(next)
      toast.success(made.length === 1 ? t('roster.playerGenerated') : t('roster.playersGenerated', { count: made.length }))
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message : t('roster.generateFailed'))
    } finally {
      setGenerating(false)
    }
  }
  return (
    // as the extractor: the list and the takers on the left, the lineup on a vertical pitch in its own card on the right
    <div className="grid h-full min-h-96 grid-rows-[100%_auto] gap-4 xl:grid-cols-[minmax(0,1fr)_360px] xl:grid-rows-[minmax(0,1fr)]">
      <div className="flex min-h-0 min-w-0 flex-col gap-4">
      <Card className="min-h-0 flex-1 gap-2 py-3">
        <CardHeader className="flex flex-wrap items-center justify-between gap-2">
          <CardTitle className="flex items-center gap-2">
            {t('squad.title')}
            <Tooltip>
              <TooltipTrigger asChild>
                <button type="button" aria-label={t('squad.hint', { max: team.max_squad })} className="cursor-help rounded-sm text-muted-foreground">
                  <CircleHelp className="size-4" />
                </button>
              </TooltipTrigger>
              <TooltipContent>{t('squad.hint', { max: team.max_squad })}</TooltipContent>
            </Tooltip>
          </CardTitle>
          <CardAction className="flex flex-wrap justify-end gap-2">
            <Button variant="outline" size="sm" onClick={autoPick} disabled={slots.length === 0 || kept.length === 0} title={t('squad.autoHint')}>
              <Wand2 /> {t('squad.auto')}
            </Button>
            <Button variant="outline" size="sm" onClick={() => setAdding(true)}>
              <Plus /> {t('squad.add')}
            </Button>
            {team.is_new && (
              <Button variant="outline" size="sm" onClick={() => setConfirmingGenerate(true)} disabled={generating || missing === 0}>
                {generating ? <Loader2 className="animate-spin" /> : <Dices />} {t('roster.generatePlayers')}
              </Button>
            )}
          </CardAction>
        </CardHeader>
        <CardContent className="min-h-0 flex-1 overflow-auto [&>[data-slot=table-container]]:overflow-visible">
        <div className="mb-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-sm">
          <span className="text-muted-foreground">{t('squad.count', { count: inPatch, max: team.max_squad, total: rows.length })}</span>
          <span className={cn('tabular-nums', starters.length !== 11 && 'text-amber-600 dark:text-amber-400')}>{t('squad.starters', { count: starters.length })}</span>
          <span className="tabular-nums">{t('squad.bench', { count: rows.filter((r) => r.slot === BENCH).length })}</span>
        </div>
        {starters.length < 11 && rows.length >= 11 && <p className="mb-2 text-xs text-amber-600 dark:text-amber-400">{t('squad.fillHint')}</p>}
        {kept.length < 11 && <p className="mb-2 text-xs text-amber-600 dark:text-amber-400">{t('squad.tooFew')}</p>}
        <Table>
          <TableHeader className="sticky top-0 z-10 bg-card shadow-[0_1px_0_var(--border)]">
            <TableRow>
              <TableHead>{t('col.name')}</TableHead>
              <TableHead className="w-20 text-center">{t('col.overall')}</TableHead>
              <TableHead className="w-24 text-center">{t('col.number')}</TableHead>
              <TableHead className="w-44 text-center">{t('col.position')}</TableHead>
              {ROLES.map(({ column, label, icon: Icon }) => (
                <TableHead key={column} className="w-8 px-1 text-center" title={t(label)}>
                  <Icon className="mx-auto size-4" aria-label={t(label)} />
                </TableHead>
              ))}
              <TableHead className="w-28 text-center">{t('roster.inPatch')}</TableHead>
              <TableHead className="w-28" />
              <TableHead className="w-16" />
            </TableRow>
          </TableHeader>
          <TableBody>
            {shown.map((r) => {
              const p = info[r.player]
              const overLimit = !r.hidden && kept.indexOf(r) >= team.max_squad
              return (
                <TableRow
                  key={r.player}
                  draggable
                  onDragStart={() => setDragged({ player: r.player, slot: r.slot })}
                  onDragEnd={() => setDragged(null)}
                  onDragOver={(e) => e.preventDefault()}
                  onDrop={(e) => {
                    e.preventDefault()
                    if (dragged) swap(dragged, { player: r.player, slot: r.slot })
                    setDragged(null)
                    setPicked(null)
                  }}
                  onClick={(e) => {
                    if ((e.target as HTMLElement).closest(INTERACTIVE)) return
                    pick({ player: r.player, slot: r.slot })
                  }}
                  className={cn('cursor-pointer', picked?.player === r.player && 'bg-primary/10 hover:bg-primary/15')}
                >
                  <TableCell>
                    <span className="flex items-center gap-2">
                      <Photo id={r.player} size={64} available={p?.has_photo ?? true} className="size-8 shrink-0 rounded-full bg-muted object-cover" />
                      <Link to={`/players/${r.player}`} state={linkState} className={cn('font-medium underline-offset-4 hover:underline', (r.hidden || overLimit) && 'text-muted-foreground')}>
                        {p?.name ?? `#${r.player}`}
                      </Link>
                      {p?.has_face && <ScanFace className="size-4 shrink-0 text-emerald-600 dark:text-emerald-400" aria-label={t('squad.hasFace')} />}
                      {/* the game's players say original / updated; the ones the user made have no badge */}
                      {!p?.is_new && <OriginalBadge edited={p?.edited} />}
                      {p?.hidden && <OutOfPatchBadge />}
                      {r.hidden ? <OutOfPatchBadge label={t('playerTeams.hidden')} /> : overLimit && <OutOfPatchBadge label={t('squad.overLimit')} />}
                    </span>
                  </TableCell>
                  <TableCell className="text-center">
                    <OverallBadge value={p?.overall ?? null} />
                  </TableCell>
                  <TableCell>
                    <Input
                      type="number"
                      min={1}
                      max={99}
                      className={cn('h-8 min-w-14 text-center tabular-nums', r.jersey !== null && repeated.has(r.jersey) && 'border-destructive')}
                      value={r.jersey ?? ''}
                      onChange={(e) => setRows(rows.map((x) => (x.player === r.player ? { ...x, jersey: e.target.value === '' ? null : Math.min(99, Math.max(1, Number(e.target.value))) } : x)))}
                    />
                  </TableCell>
                  <TableCell>
                    <Select value={String(r.slot)} onValueChange={(v) => setSlot(r.player, Number(v))}>
                      <SelectTrigger size="sm" className="w-full">
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        {slots.map((code) => (
                          <SelectItem key={code} value={String(code)}>
                            {posName(code)}
                          </SelectItem>
                        ))}
                        {r.slot < BENCH && !slots.includes(r.slot) && <SelectItem value={String(r.slot)}>{posName(r.slot)}</SelectItem>}
                        <SelectItem value={String(BENCH)}>{t('squad.benchRole')}</SelectItem>
                        <SelectItem value={String(RESERVE)}>{t('squad.reserveRole')}</SelectItem>
                      </SelectContent>
                    </Select>
                  </TableCell>
                  {ROLES.map(({ column, label, icon: Icon }) => (
                    <TableCell key={column} className="px-1 text-center">
                      {roleValue(column) === r.player && <Icon className="mx-auto size-4 text-primary" aria-label={t(label)} />}
                    </TableCell>
                  ))}
                  <TableCell className="text-center">
                    <Switch
                      checked={!r.hidden}
                      title={r.hidden ? t('squad.showHint') : t('squad.hideHint')}
                      onCheckedChange={(v) => setRows(rows.map((x) => (x.player === r.player ? { ...x, hidden: !v } : x)))}
                    />
                  </TableCell>
                  <TableCell>
                    <Button variant="ghost" size="sm" title={t('squad.remove')} onClick={() => setRows(rows.filter((x) => x.player !== r.player))}>
                      <UserMinus /> {t('common.remove')}
                    </Button>
                  </TableCell>
                  <TableCell>
                    <EntityIssues kind="player" id={r.player} />
                  </TableCell>
                </TableRow>
              )
            })}
            {rows.length === 0 && (
              <TableRow>
                <TableCell colSpan={6 + ROLES.length} className="py-8 text-center text-muted-foreground">
                  {t('squad.empty')}
                </TableCell>
              </TableRow>
            )}
          </TableBody>
        </Table>
        </CardContent>
        <AddPlayerDialog
          open={adding}
          onOpenChange={setAdding}
          chosen={rows.map((r) => r.player)}
          onPick={(p) => {
            setAdded((a) => ({ ...a, [p.id]: infoOf({ ...p, is_new: !!(p as { is_new?: boolean }).is_new, edited: !!(p as { edited?: boolean }).edited }) }))
            // a free position of the formation that suits him: his own, else the nearest one (a goalkeeper only in goal)
            setRows([...rows, { player: p.id, jersey: freeNumber(), slot: placeFor(p.position, rows) }])
          }}
        />
        <AlertDialog open={confirmingGenerate} onOpenChange={setConfirmingGenerate}>
          <AlertDialogContent>
            <AlertDialogHeader>
              <AlertDialogTitle>{t('roster.generateTitle')}</AlertDialogTitle>
              <AlertDialogDescription>
                {missing === 1
                  ? t('roster.generateDescriptionOne', { max: squadOf, position: posName(plan[0]) })
                  : t('roster.generateDescription', { count: missing, max: squadOf, positions: plan.map(posName).join(', ') })}
              </AlertDialogDescription>
            </AlertDialogHeader>
            <AlertDialogFooter>
              <AlertDialogCancel>{t('common.cancel')}</AlertDialogCancel>
              <AlertDialogAction onClick={() => void generatePlayers()}>{t('roster.generatePlayers')}</AlertDialogAction>
            </AlertDialogFooter>
          </AlertDialogContent>
        </AlertDialog>
      </Card>
      <Section title={t('takers.title')} description={t('takers.description')} scroll className="max-h-[max(9rem,calc(100%-17rem))] shrink-0 gap-2 py-3">
        <div className="grid gap-4 sm:grid-cols-2">
          {ROLES.map(({ column, label, icon: Icon }) => {
            const value = roleValue(column)
            return (
              <div key={column} className="grid gap-1.5 text-sm">
                <span className="flex items-center gap-1.5 font-medium">
                  <Icon className="size-4" /> {t(label)}
                </span>
                <Select value={value != null ? String(value) : ''} onValueChange={(v) => setField(column, Number(v))}>
                  <SelectTrigger className={cn('w-full', fields[column] !== undefined && fields[column] !== team.values[column] && 'border-primary')}>
                    <SelectValue placeholder={t('takers.auto')} />
                  </SelectTrigger>
                  <SelectContent>
                    {takerChoices.map((r) => (
                      <SelectItem key={r.player} value={String(r.player)}>
                        {info[r.player]?.name ?? `#${r.player}`}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
            )
          })}
        </div>
      </Section>
      </div>
      <Section title={t('squad.formation')} scroll className="self-start xl:max-h-full">
        <div className="space-y-2">
          {/* the formation picked here; the pitch below shows the lineup in it */}
          <Button
            variant="outline"
            className={cn('w-full justify-between font-normal', !current && 'border-amber-500 text-amber-700 dark:text-amber-400')}
            onClick={() => setPickingFormation(true)}
          >
            {current ? (
              <span className="flex items-center gap-2">
                <FormationMini positions={current.positions} className="h-5 w-7" />
                {current.name}
              </span>
            ) : (
              t('squad.formationPick')
            )}
            <ChevronDown className="opacity-50" />
          </Button>
          <PickerDialog
            open={pickingFormation}
            onOpenChange={(o) => {
              setPickingFormation(o)
              if (!o) setFormationQuery('')
            }}
            title={t('formations.choose')}
            description={t('squad.formationPickHint')}
            placeholder={t('formations.search')}
            query={formationQuery}
            onQuery={setFormationQuery}
            groups={formationGroups}
            empty={t('field.pick.empty')}
            actionLabel={t('field.pick.choose')}
            onPick={(id) => {
              changeFormation(String(id))
              setPickingFormation(false)
              setFormationQuery('')
            }}
          />
          {current?.is_new && (
            <p className="text-xs text-muted-foreground">
              {t('squad.importedFormationHint', { count: current.teams ?? 1 })}{' '}
              <Link to={`/formations/${current.id}`} className="underline underline-offset-4">
                {t('squad.openFormation')}
              </Link>
            </p>
          )}
          {laidOut?.spots ? (
            <FormationPitch
              columns={pitchColumns}
              vertical
              arrows={false}
              captions={slots.map(posName)}
              inner={occupants.map((r) => (r?.jersey != null ? String(r.jersey) : null))}
              labels={occupants.map((r) => (r ? shortName(info[r.player]?.name ?? `#${r.player}`) : '—'))}
              dim={occupants.map((r) => !r)}
              colors={occupants.map((r) => (r ? info[r.player]?.position : undefined))}
              selected={pickedSlot !== undefined && pickedSlot < BENCH ? slots.indexOf(pickedSlot) : null}
              onSelect={(i) => pick(placeAt(i))}
              onDrop={(i) => {
                if (dragged) swap(dragged, placeAt(i))
                setDragged(null)
                setPicked(null)
              }}
            />
          ) : (
            <p className="rounded-md border border-dashed p-6 text-center text-sm text-muted-foreground">{t('squad.pitchEmpty')}</p>
          )}
          <p className="text-xs text-muted-foreground">{t('squad.pitchHint')}</p>
        </div>
      </Section>
    </div>
  )
}
