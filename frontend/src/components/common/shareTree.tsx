import { ArrowRight, Building2, Check, ChevronDown, ChevronRight, CaseSensitive, CircleDot, Eye, Footprints, Hand, Hash, LayoutGrid, Megaphone, Minus, Music, Scissors, Smile, Volleyball } from 'lucide-react'
import { useMemo, useState } from 'react'
import { shareFontUrl, sharePictureUrl } from '@/api/client'
import type { ChantOutcome, FontOutcome, GenericOutcome, ShareKind, ShareNode, ShareTree, UpdateGroup } from '@/api/types'
import { Badge } from '@/components/common/detail'
import { CountryFlag, Crest, LeagueImage, Photo } from '@/components/common/pictures'
import { Swatch } from '@/components/equipment/fonts'
import { hasMessage, useI18n, type MessageKey } from '@/i18n'
import { cn } from '@/lib/utils'

// The selection tree of the import page and of the export dialog: the same rows, marks and kind badges as the
// extractor's export tree (fifa-patch-extractor, components/common/selectionTree.tsx), with the choice kept here.

export type TreeState = 'full' | 'part' | 'only' | 'none'

/** The kind badge in front of each row: its label and color (same color for the same kind of thing). */
const KIND_BADGE: Record<ShareKind, [MessageKey, string]> = {
  country: ['tree.kind.country', 'bg-sky-500/15 text-sky-700 dark:text-sky-300'],
  league: ['tree.kind.league', 'bg-violet-500/15 text-violet-700 dark:text-violet-300'],
  team: ['tree.kind.team', 'bg-emerald-500/15 text-emerald-700 dark:text-emerald-300'],
  player: ['tree.kind.player', 'bg-amber-500/15 text-amber-700 dark:text-amber-300'],
  stadium: ['tree.kind.stadium', 'bg-orange-500/15 text-orange-700 dark:text-orange-300'],
  ball: ['tree.kind.ball', 'bg-rose-500/15 text-rose-700 dark:text-rose-300'],
  adboard: ['tree.kind.adboard', 'bg-cyan-500/15 text-cyan-700 dark:text-cyan-300'],
  formation: ['tree.kind.formation', 'bg-teal-500/15 text-teal-700 dark:text-teal-300'],
  boot: ['tree.kind.boot', 'bg-lime-500/15 text-lime-700 dark:text-lime-300'],
  glove: ['tree.kind.glove', 'bg-fuchsia-500/15 text-fuchsia-700 dark:text-fuchsia-300'],
  numberfont: ['tree.kind.font', 'bg-indigo-500/15 text-indigo-700 dark:text-indigo-300'],
  namefont: ['tree.kind.font', 'bg-indigo-500/15 text-indigo-700 dark:text-indigo-300'],
  chant: ['tree.kind.chant', 'bg-pink-500/15 text-pink-700 dark:text-pink-300'],
}

function KindBadge({ kind }: { kind: ShareKind }) {
  const { t } = useI18n()
  const [label, color] = KIND_BADGE[kind]
  return <span className={cn('inline-flex w-16 shrink-0 justify-center rounded px-1.5 py-0.5 text-[11px] font-medium', color)}>{t(label)}</span>
}

/** The tree's checkbox: ✓ it and everything inside, – some of it, • it alone. */
export function TreeBox({ state, onClick, disabled, label }: { state: TreeState; onClick: () => void; disabled?: boolean; label: string }) {
  return (
    <button
      type="button"
      role="checkbox"
      aria-checked={state === 'full' ? true : state === 'none' ? false : 'mixed'}
      aria-label={label}
      title={label}
      disabled={disabled}
      onClick={(e) => {
        e.stopPropagation()
        onClick()
      }}
      className={cn(
        'flex size-4 shrink-0 items-center justify-center rounded-[4px] border border-input outline-none transition-colors focus-visible:ring-3 focus-visible:ring-ring/50 disabled:opacity-50 dark:bg-input/30 [&>svg]:size-3.5',
        state === 'full' && 'border-primary bg-primary text-primary-foreground dark:bg-primary',
        (state === 'part' || state === 'only') && 'border-primary bg-primary/15 text-primary',
      )}
    >
      {state === 'full' && <Check />}
      {state === 'part' && <Minus />}
      {state === 'only' && <span className="size-1.5 rounded-full bg-current" />}
    </button>
  )
}

/** The legend of the three marks. */
export function TreeLegend() {
  const { t } = useI18n()
  const item = (state: TreeState, text: string) => (
    <span className="flex items-center gap-1.5">
      <span className="pointer-events-none">
        <TreeBox state={state} onClick={() => {}} label={text} />
      </span>
      {text}
    </span>
  )
  return (
    <div className="flex flex-wrap gap-4 text-xs text-muted-foreground">
      {item('full', t('tree.legendFull'))}
      {item('part', t('tree.legendPart'))}
      {item('only', t('tree.legendOnly'))}
    </div>
  )
}

// ---------------------------------------------------------------- the choice

/** The items right under a node: its children and the parts it brings that may be left out (fonts, eyes, hair). */
const under = (n: ShareNode | undefined) => [...(n?.children ?? []), ...(n?.generic ?? []).flatMap((g) => (g.key ? [g.key] : []))]

/** Every key below `key` (each once, even when an item is under two parents). */
function below(tree: ShareTree, key: string): string[] {
  const out = new Set<string>()
  const walk = (k: string) => {
    for (const c of under(tree.nodes[k])) {
      if (out.has(c) || c === key) continue
      out.add(c)
      walk(c)
    }
  }
  walk(key)
  return [...out]
}

const usable = (n: ShareNode | undefined) => !!n && !n.error

/** The kinds of the "by kind" boxes, in this order (a kind not listed goes at the end); the two fonts are one. */
const KIND_ORDER = ['country', 'league', 'team', 'player', 'stadium', 'ball', 'adboard', 'formation', 'boot', 'glove', 'font', 'chant', 'eyes', 'hair', 'beard']
const kindGroup = (kind: string) => (kind === 'numberfont' || kind === 'namefont' ? 'font' : kind)

/** The parts the user changed since the last import, of every update: they start unticked (what the user did here
 * wins over the file; ticking one brings the file's). */
const editedParts = (tree: ShareTree | null): Record<string, Set<string>> => {
  const out: Record<string, Set<string>> = {}
  if (tree)
    for (const n of Object.values(tree.nodes)) {
      const mine = (n.groups ?? []).filter((g) => g.edited).map((g) => g.key)
      if (mine.length) out[n.key] = new Set(mine)
    }
  return out
}

/** The picked items of a tree and the clicks that change them. `initial`: the keys picked at first. */
export function useTreeChoice(tree: ShareTree | null, initial: (n: ShareNode) => boolean) {
  const [picked, setPicked] = useState<Set<string>>(() => new Set(tree ? Object.values(tree.nodes).filter((n) => usable(n) && initial(n)).map((n) => n.key) : []))
  // updates (an item that came in from the same origin before) that come in as new items instead
  const [asNew, setAsNew] = useState<Set<string>>(() => new Set())
  // the parts of an update that stay as the project has them: {item key: groups} (unticked under "Choose what to update")
  const [kept, setKept] = useState<Record<string, Set<string>>>(() => editedParts(tree))
  const [forToken, setForToken] = useState(tree?.token)
  if (tree && forToken !== tree.token) {
    // a new tree (another zip): its own first choice
    setForToken(tree.token)
    setPicked(new Set(Object.values(tree.nodes).filter((n) => usable(n) && initial(n)).map((n) => n.key)))
    setAsNew(new Set())
    setKept(editedParts(tree))
  }
  const insideOf = useMemo(() => {
    const out: Record<string, string[]> = {}
    if (tree) for (const k of Object.keys(tree.nodes)) out[k] = below(tree, k).filter((c) => usable(tree.nodes[c]))
    return out
  }, [tree])
  // what counts as inside: a stadium that is the game's own is left out at first, so it counts only when picked
  const countedIn = (key: string) => (insideOf[key] ?? []).filter((k) => !tree?.nodes[k]?.game_has || picked.has(k))
  // the usable items of each kind (a country the game already has counts only when picked: it is left out at first)
  const byKind = useMemo(() => {
    const out = new Map<string, ShareNode[]>()
    if (tree)
      for (const n of Object.values(tree.nodes)) {
        if (!usable(n)) continue
        const g = kindGroup(n.kind)
        const list = out.get(g)
        if (list) list.push(n)
        else out.set(g, [n])
      }
    const rank = (g: string) => (KIND_ORDER.includes(g) ? KIND_ORDER.indexOf(g) : KIND_ORDER.length)
    return [...out.entries()].sort((a, b) => rank(a[0]) - rank(b[0]))
  }, [tree])
  const kindCount = (nodes: ShareNode[]) => {
    const on = nodes.filter((n) => picked.has(n.key)).length
    const total = nodes.filter((n) => !n.game_has || picked.has(n.key)).length
    return { on, total }
  }
  const state = (key: string): TreeState => {
    const own = picked.has(key)
    const inside = countedIn(key)
    if (!inside.length) return own ? 'full' : 'none'
    const on = inside.filter((k) => picked.has(k)).length
    if (own && on === inside.length) return 'full'
    if (own && on === 0) return 'only'
    return own || on > 0 ? 'part' : 'none'
  }
  const change = (keys: string[], on: boolean) =>
    setPicked((prev) => {
      const next = new Set(prev)
      for (const k of keys) if (on) next.add(k)
      else next.delete(k)
      return next
    })
  return {
    picked,
    asNew,
    kept,
    /** a part of an update: comes from the file (the first choice) or stays as the project has it */
    toggleKeep: (key: string, group: string) =>
      setKept((prev) => {
        const next = new Set(prev[key])
        if (next.has(group)) next.delete(group)
        else next.add(group)
        return { ...prev, [key]: next }
      }),
    /** an update: comes in as a new item, or updates what came in before (the first choice) */
    toggleNew: (key: string) =>
      setAsNew((prev) => {
        const next = new Set(prev)
        if (next.has(key)) next.delete(key)
        else next.add(key)
        return next
      }),
    state,
    count: (key: string) => {
      const inside = countedIn(key)
      return { on: inside.filter((k) => picked.has(k)).length, total: inside.length }
    },
    /** ✓ = it and everything inside; a click on a full one takes it all out. A country the game already has
     * (a package's): only what is inside, the country itself stays the game's unless asked for (`self`); the same for
     * an untouched stadium of the game inside a team */
    toggle: (key: string) => {
      const node = tree?.nodes[key]
      if (node?.kind === 'stadium' && node.game_has) return change([key], !picked.has(key))
      const all = insideOf[key] ?? []
      const inside = countedIn(key)
      if (node?.game_has) {
        const on = !inside.every((k) => picked.has(k))
        change(on ? inside : all, on)
      } else {
        const on = state(key) !== 'full'
        change([key, ...(on ? inside : all)], on)
      }
    },
    /** the item itself, in or out (nothing inside changes) */
    self: (key: string) => change([key], !picked.has(key)),
    /** it alone (nothing inside) */
    only: (key: string) => {
      change(insideOf[key] ?? [], false)
      change([key], true)
    },
    setAll: (on: boolean) => tree && change(Object.values(tree.nodes).filter((n) => usable(n) && !n.game_has).map((n) => n.key), on),
    /** the kinds in the tree, each with how many of its items are picked */
    kinds: () =>
      byKind.map(([kind, nodes]) => {
        const { on, total } = kindCount(nodes)
        const state: TreeState = on === 0 ? 'none' : on >= total ? 'full' : 'part'
        return { kind, on, total, state }
      }),
    /** every item of a kind in (as at first: a country the game already has stays out) or out; the rest stays */
    toggleKind: (kind: string) => {
      const nodes = byKind.find(([k]) => k === kind)?.[1] ?? []
      const { on, total } = kindCount(nodes)
      if (on > 0 && on >= total) change(nodes.map((n) => n.key), false)
      else change(nodes.filter((n) => !n.game_has).map((n) => n.key), true)
    },
  }
}

export type TreeChoice = ReturnType<typeof useTreeChoice>

/** The parts each picked update keeps as the project has them, as the import sends them ({item key: [group]}). */
export function keepOf(choice: TreeChoice): Record<string, string[]> {
  const out: Record<string, string[]> = {}
  for (const [key, groups] of Object.entries(choice.kept))
    if (groups.size > 0 && choice.picked.has(key) && !choice.asNew.has(key)) out[key] = [...groups]
  return out
}

/** One box per kind of item in the tree: unticked, every item of that kind is left out (the tree shows it); the
 * items can still be picked one by one below. */
export function KindChoice({ choice }: { choice: TreeChoice }) {
  const { t } = useI18n()
  const kinds = choice.kinds()
  if (kinds.length < 2) return null
  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-2 text-sm">
      <span className="text-xs text-muted-foreground" title={t('tree.byKindHint')}>
        {t('tree.byKind')}
      </span>
      {kinds.map((k) => {
        const label = t(`tree.kind.${k.kind}` as MessageKey)
        return (
          // a div, not a label: a label would click the box a second time
          <div key={k.kind} className="flex cursor-pointer items-center gap-1.5 select-none" onClick={() => choice.toggleKind(k.kind)}>
            <TreeBox state={k.state} onClick={() => choice.toggleKind(k.kind)} label={label} />
            {label}
            <span className="text-xs text-muted-foreground tabular-nums">
              {k.on}/{k.total}
            </span>
          </div>
        )
      })}
    </div>
  )
}

// ---------------------------------------------------------------- the rows

const ICONS: Partial<Record<ShareKind, typeof Building2>> = { stadium: Building2, adboard: Megaphone, formation: LayoutGrid, boot: Footprints, glove: Hand, ball: Volleyball, numberfont: Hash, namefont: CaseSensitive }

/** `live`: the items are in the project (an export): the app's own picture of each, as its screens show it. */
function NodePicture({ token, n, live }: { token: string; n: ShareNode; live: boolean }) {
  const box = 'size-6 shrink-0 object-contain'
  if (n.picture && !(live && (n.kind === 'team' || n.kind === 'country' || n.kind === 'league')))
    return <img src={sharePictureUrl(token, n.key)} alt="" className={cn(box, n.kind === 'player' && 'rounded-full')} loading="lazy" />
  if ((live || !n.created) && n.id >= 0) {
    // in the project, or one of the game's items changed without a picture of its own: the app's picture
    if (n.kind === 'country') return <CountryFlag id={n.id} size={32} className="h-4 w-6 shrink-0" />
    if (n.kind === 'league') return <LeagueImage id={n.id} size={32} className={box} />
    if (n.kind === 'team') return <Crest id={n.id} size={32} className={box} />
    if (n.kind === 'player') return <Photo id={n.id} size={32} className={cn(box, 'rounded-full')} />
  }
  const Icon = ICONS[n.kind] ?? CircleDot
  return <Icon className="size-4 shrink-0 text-muted-foreground" />
}

/** What happens to the item's id (import): kept, a new one (taken, or out of the range the app uses), it replaces
 * the changes the project already has, or it updates what came in from the same origin before (`asNew`: it comes in
 * as a new item instead). */
function IdNote({ n, picked, asNew, keeping }: { n: ShareNode; picked: boolean; asNew: boolean; keeping: number }) {
  const { t } = useI18n()
  if (n.error) return <Badge tone="warn">{t(`share.error.${n.error}`)}</Badge>
  // left out, the game's own is used: no new id to warn about (ticked, it comes in as a new country)
  if (n.game_has && !picked) {
    const differs = (n.differs ?? []).map((d) => t(`share.differs.${d}`)).join(', ')
    return <span className="min-w-0 truncate text-xs text-muted-foreground">{differs ? t('share.gameHasDiffers', { differs }) : t('share.gameHas')}</span>
  }
  if (n.reason === 'updates' && asNew) {
    if (n.alt_reason === 'taken') return <Badge tone="warn">{t('share.idTaken', { id: n.id, newId: n.alt_id ?? '' })}</Badge>
    return <span className="shrink-0 text-xs text-muted-foreground">{t('share.idNew', { newId: n.alt_id ?? '' })}</span>
  }
  if (n.reason === 'updates' && keeping > 0) return <Badge>{t('share.updatesKeeping', { id: n.new_id ?? '', count: keeping })}</Badge>
  if (n.reason === 'updates')
    return n.changed ? <Badge tone="warn">{t('share.updatesChanged', { id: n.new_id ?? '' })}</Badge> : <Badge>{t('share.updates', { id: n.new_id ?? '' })}</Badge>
  if (n.reason === 'taken') return <Badge tone="warn">{t('share.idTaken', { id: n.id, newId: n.new_id ?? '' })}</Badge>
  if (n.reason === 'range') return <span className="shrink-0 text-xs text-muted-foreground">{t('share.idNew', { newId: n.new_id ?? '' })}</span>
  if (n.reason === 'replaces') return <Badge tone="warn">{t('share.replaces')}</Badge>
  return null
}

/** The checkbox of a part that is the project's, new or already there (the game's own has nothing to leave out). */
function PartBox({ choice, partKey }: { choice: TreeChoice; partKey: string | null }) {
  const { t } = useI18n()
  if (!partKey) return <span className="w-4 shrink-0" />
  const state = choice.state(partKey)
  return <TreeBox state={state} onClick={() => choice.toggle(partKey)} label={state === 'full' ? t('tree.remove') : t('tree.add')} />
}

/** A generic part a player brings (import), with what happens to it (new in this Studio: the extractor's tree has no
 * such row). `owner`: the player comes in (left out, the part makes him get the game's). */
function GenericRow({ g, depth, choice, owner }: { g: GenericOutcome; depth: number; choice: TreeChoice; owner: boolean }) {
  const { t } = useI18n()
  const out = !!g.key && !choice.picked.has(g.key)
  const shown = out ? g.instead : g.how !== 'new' ? g.to : null // the game's or the project's: its picture is there
  const [failed, setFailed] = useState<number | null>(null) // the code without a picture (it comes in with this zip)
  const hair = g.part === 'hair'
  const beard = g.part === 'beard'
  const text = (key: string) =>
    (hair ? `share.generic.hair.${key}` : beard ? `share.generic.beard.${key}` : `share.generic.${key}`) as MessageKey
  const note =
    g.how === 'game'
      ? t(text('game'), { code: g.code })
      : g.how === 'same'
        ? t(text('same'), { to: g.to })
        : g.how === 'new'
          ? t(text(g.to === g.code ? 'new' : 'newCode'), { code: g.code, to: g.to })
          : t(text('full'), { code: g.code, to: g.to })
  const Icon = hair ? Scissors : beard ? Smile : Eye
  return (
    <div className="flex min-h-9 items-center gap-2 border-b py-1 pr-3 hover:bg-muted/50" style={{ paddingLeft: 8 + depth * 22 }}>
      <span className="w-5 shrink-0" />
      <PartBox choice={choice} partKey={g.key} />
      <span className="inline-flex w-16 shrink-0 justify-center rounded bg-teal-500/15 px-1.5 py-0.5 text-[11px] font-medium text-teal-700 dark:text-teal-300">
        {t(hair ? 'tree.kind.hair' : beard ? 'tree.kind.beard' : 'tree.kind.eyes')}
      </span>
      {shown !== null && failed !== shown ? (
        <img
          src={`/api/appearance/${hair ? 'hairtypecode' : beard ? 'facialhairtypecode' : 'eyecolorcode'}/${shown}.png`}
          alt=""
          className={cn('size-6 shrink-0 object-cover', hair || beard ? 'rounded' : 'rounded-full')}
          loading="lazy"
          onError={() => setFailed(shown)}
        />
      ) : (
        <Icon className="size-4 shrink-0 text-muted-foreground" />
      )}
      <span className="min-w-0 truncate text-sm">{t(hair ? 'share.generic.hair.name' : beard ? 'share.generic.beard.name' : 'share.generic.eyesName', { code: g.code })}</span>
      {out ? (
        owner && g.instead !== null && <Badge>{t(hair ? 'share.generic.hair.instead' : beard ? 'share.generic.beard.instead' : 'share.generic.instead', { code: g.instead })}</Badge>
      ) : g.how === 'new' ? (
        <Badge tone="warn">{note}</Badge>
      ) : (
        <span className="shrink-0 text-xs text-muted-foreground">{note}</span>
      )}
      {!g.key && <span className="ml-auto shrink-0 text-xs text-muted-foreground">{t('share.generic.withPlayer')}</span>}
    </div>
  )
}

/** A kit font a team brings (import): the same row as the generic parts, with the colors it shows; left out, the colors
 * the numbers get instead (in red when they look different). */
function FontRow({ f, token, team, depth, choice, owner }: { f: FontOutcome; token: string; team: string; depth: number; choice: TreeChoice; owner: boolean }) {
  const { t } = useI18n()
  const out = !!f.key && !choice.picked.has(f.key) && owner
  const off = out ? f.swaps.filter((s) => s.off).length : 0
  const [failed, setFailed] = useState(false)
  const name = f.part === 'namefont'
  const Icon = name ? CaseSensitive : Hash
  const title = f.name ?? (f.code === null ? t('share.font.ofTeam') : t('share.font.id', { code: f.code }))
  const use = name ? t('share.font.useName') : t(f.uses.length > 1 ? 'share.font.useBoth' : f.uses[0] === 'shorts' ? 'share.font.useShorts' : 'share.font.useShirt')
  const note = t(`share.font.${f.how}`, { to: f.to })
  return (
    <div className="flex min-h-9 items-center gap-2 border-b py-1 pr-3 hover:bg-muted/50" style={{ paddingLeft: 8 + depth * 22 }}>
      <span className="w-5 shrink-0" />
      <PartBox choice={choice} partKey={f.key} />
      <KindBadge kind={f.part} />
      {f.file && !failed ? (
        <img src={shareFontUrl(token, team, f.file)} alt="" className="h-6 w-12 shrink-0 rounded object-cover" loading="lazy" onError={() => setFailed(true)} />
      ) : (
        <Icon className="size-4 shrink-0 text-muted-foreground" />
      )}
      <span className="min-w-0 truncate text-sm">{title}</span>
      <span className="shrink-0 text-xs text-muted-foreground">{use}</span>
      {f.colors.map((c, i) => (
        <span key={c.join()} className="flex shrink-0 items-center gap-0.5">
          <Swatch rgb={c} title={`RGB ${c.join(', ')}`} />
          {out && f.swaps[i]?.to && (
            <>
              <ArrowRight className="size-3 text-muted-foreground" />
              <Swatch rgb={f.swaps[i].to} title={`RGB ${f.swaps[i].to.join(', ')}`} />
            </>
          )}
        </span>
      ))}
      {out ? (
        <>
          <Badge>{t(name ? 'share.font.insteadName' : 'share.font.insteadNumber', { list: f.instead.join(', ') })}</Badge>
          {off > 0 && <Badge className="bg-destructive/15 text-destructive dark:text-red-300">{t('share.font.colorOff', { count: off })}</Badge>}
        </>
      ) : f.key && !choice.picked.has(f.key) ? null : f.how === 'new' || f.how === 'closest' ? (
        <Badge tone="warn">{note}</Badge>
      ) : (
        <span className="shrink-0 text-xs text-muted-foreground">{note}</span>
      )}
      {!f.key && <span className="ml-auto shrink-0 text-xs text-muted-foreground">{t('share.font.withTeam')}</span>}
    </div>
  )
}

/** A crowd chant a team brings (import): its name and the moments the source game plays it in; it comes in only with
 * its team (the extractor's chant row, without the player: the zip is not decoded here). */
function ChantRow({ c, depth, choice }: { c: ChantOutcome; depth: number; choice: TreeChoice }) {
  const { t } = useI18n()
  const groups = c.groups.map((group) => {
    const key = `chants.group.${group}`
    return hasMessage(key) ? t(key as MessageKey) : group
  })
  return (
    <div className="flex min-h-9 items-center gap-2 border-b py-1 pr-3 hover:bg-muted/50" style={{ paddingLeft: 8 + depth * 22 }}>
      <span className="w-5 shrink-0" />
      <PartBox choice={choice} partKey={c.key} />
      <KindBadge kind="chant" />
      <Music className="size-4 shrink-0 text-muted-foreground" />
      <span className="min-w-0 truncate text-sm">{c.name ?? t('chants.unnamed', { code: c.code ?? '?' })}</span>
      {groups.length > 0 && <span className="min-w-0 truncate text-xs text-muted-foreground">{groups.join(' · ')}</span>}
      <span className="ml-auto shrink-0 text-xs text-muted-foreground">{t('share.chant.withTeam')}</span>
    </div>
  )
}

/** The formation a team brings (import): shown only, its checkbox locked. It always comes with the team, in the
 * team's "Formation and squad" part, so it is off when the team is left out or that part stays as the project has it. */
function FormationRow({ n, depth, choice }: { n: ShareNode; depth: number; choice: TreeChoice }) {
  const { t } = useI18n()
  const f = n.formation
  if (!f) return null
  const update = n.reason === 'updates' && !choice.asNew.has(n.key)
  const kept = update && !!choice.kept[n.key]?.has('lineup')
  const on = choice.picked.has(n.key) && !kept
  return (
    <div className="flex min-h-9 items-center gap-2 border-b py-1 pr-3 hover:bg-muted/50" style={{ paddingLeft: 8 + depth * 22 }} title={t('share.formation.hint')}>
      <span className="w-5 shrink-0" />
      <TreeBox state={on ? 'full' : 'none'} disabled onClick={() => {}} label={t('tree.kind.formation')} />
      <KindBadge kind="formation" />
      <LayoutGrid className="size-4 shrink-0 text-muted-foreground" />
      <span className="min-w-0 truncate text-sm">{f.name ?? '—'}</span>
      {f.game && <Badge>{t('share.formation.game')}</Badge>}
      <span className="ml-auto shrink-0 text-xs text-muted-foreground">{t(kept ? 'share.formation.kept' : 'share.formation.withTeam')}</span>
    </div>
  )
}

/** The parts of an update that differ from the file (new in this Studio: the extractor's tree has no such rows):
 * ticked, the part comes from the file; unticked, it stays as the project has it. */
function UpdateParts({ n, groups, choice, depth }: { n: ShareNode; groups: UpdateGroup[]; choice: TreeChoice; depth: number }) {
  const { t } = useI18n()
  const name = (g: UpdateGroup) => {
    const key = `share.group.${n.kind}.${g.key}`
    return hasMessage(key) ? t(key as MessageKey) : g.key
  }
  return (
    <div className="border-b bg-muted/30 py-2 pr-3" style={{ paddingLeft: 8 + depth * 22 + 28 }}>
      <p className="pb-1.5 text-xs text-muted-foreground">{t('share.partsHint')}</p>
      <div className="flex flex-col gap-1.5">
        {groups.map((g) => {
          const keep = !!choice.kept[n.key]?.has(g.key)
          const outside = keep && !!g.outside && (g.key === 'lineup' || g.key === 'teams')
          return (
            // a div, not a label: a label would click the box a second time
            <div key={g.key} className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-sm">
              <div className="flex cursor-pointer items-center gap-2 select-none" onClick={() => choice.toggleKeep(n.key, g.key)}>
                <TreeBox state={keep ? 'none' : 'full'} onClick={() => choice.toggleKeep(n.key, g.key)} label={name(g)} />
                {name(g)}
              </div>
              {g.edited && <Badge tone="warn">{t('share.editedPart')}</Badge>}
              {outside && <span className="text-xs text-amber-700 dark:text-amber-300">{t(`share.outside.${g.key}` as MessageKey, { count: g.outside ?? 0 })}</span>}
            </div>
          )
        })}
      </div>
    </div>
  )
}

const isFont = (g: GenericOutcome | FontOutcome | ChantOutcome): g is FontOutcome => g.part === 'numberfont' || g.part === 'namefont'

function TreeRow({ tree, choice, nodeKey, depth, ids, open: startOpen, path }: { tree: ShareTree; choice: TreeChoice; nodeKey: string; depth: number; ids: boolean; open: boolean; path: string[] }) {
  const { t } = useI18n()
  const n = tree.nodes[nodeKey]
  const kids = n.children.filter((c) => !path.includes(c))
  const extras = ids ? (n.generic ?? []) : [] // the generic eyes and hair under the player, the kit fonts under the team
  const formation = ids && n.kind === 'team' && n.formation ? n.formation : null // shown only (FormationRow)
  const expandable = kids.length > 0 || extras.length > 0 || !!formation
  const [open, setOpen] = useState(startOpen)
  const [parts, setParts] = useState(false) // the parts of an update shown under the row
  const state = choice.state(n.key)
  const groups = ids && n.reason === 'updates' && choice.picked.has(n.key) && !choice.asNew.has(n.key) ? (n.groups ?? []) : []
  const keeping = groups.filter((g) => choice.kept[n.key]?.has(g.key)).length
  const count = expandable ? choice.count(n.key) : null
  return (
    <>
      <div className="flex min-h-9 items-center gap-2 border-b py-1 pr-3 hover:bg-muted/50" style={{ paddingLeft: 8 + depth * 22 }}>
        {expandable ? (
          <button
            type="button"
            className="flex size-5 shrink-0 items-center justify-center rounded text-muted-foreground hover:bg-muted"
            aria-label={open ? t('tree.close') : t('tree.open')}
            aria-expanded={open}
            onClick={() => setOpen(!open)}
          >
            {open ? <ChevronDown className="size-4" /> : <ChevronRight className="size-4" />}
          </button>
        ) : (
          <span className="w-5 shrink-0" />
        )}
        <TreeBox state={state} disabled={!!n.error} onClick={() => choice.toggle(n.key)} label={state === 'full' ? t('tree.remove') : t('tree.add')} />
        <KindBadge kind={n.kind} />
        <NodePicture token={tree.token} n={n} live={!ids} />
        <button type="button" className="min-w-0 truncate text-left text-sm" onClick={() => expandable && setOpen(!open)}>
          {n.name ?? `#${n.id}`}
        </button>
        {n.id >= 0 && <span className="shrink-0 text-xs text-muted-foreground tabular-nums">ID {n.id}</span>}
        {!n.created && <Badge>{t('share.gameItem')}</Badge>}
        {ids && <IdNote n={n} picked={choice.picked.has(n.key)} asNew={choice.asNew.has(n.key)} keeping={keeping} />}
        {groups.length > 0 && (
          <button type="button" className="shrink-0 text-xs text-primary hover:underline" aria-expanded={parts} onClick={() => setParts(!parts)}>
            {parts ? t('share.closeParts') : t('share.chooseParts')}
          </button>
        )}
        {ids && n.reason === 'updates' && n.alt_id != null && choice.picked.has(n.key) && (
          <button type="button" className="shrink-0 text-xs text-primary hover:underline" onClick={() => choice.toggleNew(n.key)}>
            {choice.asNew.has(n.key) ? t('share.updateExisting') : t('share.comeInAsNewItem')}
          </button>
        )}
        {ids && n.game_has && (choice.picked.has(n.key) || n.new_id != null) && (
          <button type="button" className="shrink-0 text-xs text-primary hover:underline" onClick={() => choice.self(n.key)}>
            {choice.picked.has(n.key) ? t('share.useGames') : n.kind === 'country' ? t('share.comeInAsNew') : t('share.comeInAsNewItem')}
          </button>
        )}
        <span className="ml-auto" />
        {state === 'only' && <Badge>{t('tree.alone')}</Badge>}
        {count && count.total > 0 && (
          <span className="text-xs text-muted-foreground tabular-nums" title={t('tree.insideHint')}>
            {t('tree.inside', { on: count.on, total: count.total })}
          </span>
        )}
        {count && count.total > 0 && !n.error && !n.game_has && (
          <button type="button" className="shrink-0 text-xs text-primary hover:underline" onClick={() => (state === 'only' ? choice.toggle(n.key) : choice.only(n.key))}>
            {state === 'only' ? t('tree.everything') : t('tree.onlyIt')}
          </button>
        )}
      </div>
      {parts && groups.length > 0 && <UpdateParts n={n} groups={groups} choice={choice} depth={depth + 1} />}
      {open && formation && <FormationRow n={n} depth={depth + 1} choice={choice} />}
      {open &&
        extras.map((g) =>
          g.part === 'chant' ? (
            <ChantRow key={g.key} c={g} depth={depth + 1} choice={choice} />
          ) : isFont(g) ? (
            <FontRow key={`${g.part}:${g.to}`} f={g} token={tree.token} team={n.key} depth={depth + 1} choice={choice} owner={choice.picked.has(n.key)} />
          ) : (
            <GenericRow key={`${g.part}:${g.code}`} g={g} depth={depth + 1} choice={choice} owner={choice.picked.has(n.key)} />
          ),
        )}
      {open && kids.map((c) => <TreeRow key={c} tree={tree} choice={choice} nodeKey={c} depth={depth + 1} ids={ids} open={false} path={[...path, n.key]} />)}
    </>
  )
}

/** The whole tree (`ids`: show what happens to each item's id, on the import page). */
export function ShareTreeView({ tree, choice, ids = false }: { tree: ShareTree; choice: TreeChoice; ids?: boolean }) {
  return (
    <div className="overflow-hidden rounded-md border">
      {tree.roots.map((k) => (
        <TreeRow key={k} tree={tree} choice={choice} nodeKey={k} depth={0} ids={ids} open={tree.roots.length === 1} path={[]} />
      ))}
    </div>
  )
}
