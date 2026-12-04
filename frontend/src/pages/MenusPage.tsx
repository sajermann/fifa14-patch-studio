import { useQuery } from '@tanstack/react-query'
import { AlertTriangle, ChevronDown, ChevronUp, Copy, Languages, Layers, Loader2, Plus, Sparkles, Trash2, Upload } from 'lucide-react'
import { type ReactNode, useEffect, useMemo, useRef, useState } from 'react'
import { api } from '@/api/client'
import type { EditForm, MenuDetail, MenuNames, MenuEdits, MenuItem, MenuItemEdit, MenuPage, MenuPicture } from '@/api/types'
import { EntryDates } from '@/components/common/dates'
import { OriginalBadge, Section } from '@/components/common/detail'
import { EditActions, NamesGrid, useEntityForm } from '@/components/common/edit'
import { Stepper } from '@/components/common/form'
import { HideButton } from '@/components/common/HideButton'
import { readPicture } from '@/components/common/pictures'
import { PickerDialog, type PickerGroup } from '@/components/common/PickerDialog'
import {
  MAX_OPTIONS,
  allItems,
  cellOf,
  cleanEdits,
  editsKey,
  fitsAt,
  gameSources,
  gridProblems,
  hiddenTabs,
  itemOptions,
  nextCopyTile,
  nextPage,
  panelItems,
  placeAt,
  shownName,
  shownPages,
  sourceLook,
  tabOrder,
  type MenuSource,
} from '@/components/menu/menuEdits'
import { LoadingBlock } from '@/components/layout/LoadingBlock'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import type { DialogWidth } from '@/components/ui/dialog-width'
import { Label } from '@/components/ui/label'
import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { useI18n } from '@/i18n'
import { toast } from '@/lib/notify'
import { cn } from '@/lib/utils'
import { useStatus, useToken } from '@/state/queries'

const TEXT_MAX = 40 // as the backend (menu_routes.TEXT_MAX)

/** A picture chosen and not saved yet: base64, and how the game will draw it (the backend's preview), or 'remove'. */
type Pending = { data: string; url: string } | 'remove'

/** The option of the menu being edited: an item (page null = the item itself) or one of its pages (its key). */
type Selection = { id: string; page: string | null }

/** Where the "add" dialog puts what the user picks: a free place of the grid (a new item) or an item (a new page). */
type AddTarget = { kind: 'item'; col: number; row: number } | { kind: 'page'; id: string }

/** The game's menus (new screen: the Street Studio has no menu editor). The main menu's tabs (show, hide, order,
 * name) and, for each tab or sub menu, its items on the game's 4 x 3 grid. Each item shows its options (the item
 * itself and its pages, at most 4) as small squares: a filled one opens that option below (name, picture, delete; the
 * item itself also its place and size), an empty one (+) adds a page that does what another item does. A free place
 * of the grid (+) gets a copy of another item. Saved as one screen (Save / Discard / back to the game's). */
export function MenusPage() {
  const { t } = useI18n()
  const token = useToken()
  const uiLang = useStatus().data?.names_language ?? 'eng_us'
  const queryKey = ['menu', token]
  const { data, isLoading, error } = useQuery({ queryKey, queryFn: () => api.menu(), enabled: !!token })
  // the game's names in every language: apart, they take a few seconds the first time (the tables fill in then)
  const gameNames = useQuery({ queryKey: ['menu-names', token], queryFn: () => api.menuNames(), enabled: !!token, staleTime: Infinity }).data ?? {}
  const [edits, setEdits] = useState<MenuEdits>({})
  const [pending, setPending] = useState<Record<string, Pending>>({})
  const savedKey = data ? editsKey(data.edits) : null
  useEffect(() => {
    if (data) setEdits(data.edits)
  }, [savedKey]) // eslint-disable-line react-hooks/exhaustive-deps
  const clearPending = () =>
    setPending((p) => {
      for (const v of Object.values(p)) if (v !== 'remove') URL.revokeObjectURL(v.url)
      return {}
    })
  const clean = useMemo(() => (data ? cleanEdits(data, edits) : {}), [data, edits])
  const extraDirty = !!data && (Object.keys(pending).length > 0 || editsKey(clean) !== editsKey(cleanEdits(data, data.edits)))
  // the screen's own state (edits, pictures) goes through the common form for Save / Discard / back to the game's
  const entity = useEntityForm<MenuDetail & EditForm>({
    kind: 'menu',
    data: data ? { ...data, values: {}, saved: {}, fields: [] } : undefined,
    queryKey,
    invalidate: ['menu'],
    save: async () => {
      const pictures: Record<string, string | null> = {}
      for (const [slot, p] of Object.entries(pending)) pictures[slot] = p === 'remove' ? null : p.data
      const saved = await api.saveMenu({ edits: clean, pictures })
      clearPending()
      return { ...saved, values: {}, saved: {}, fields: [] }
    },
    reset: async () => {
      clearPending()
      return { ...(await api.resetMenu()), values: {}, saved: {}, fields: [] }
    },
    extraDirty,
    onDiscard: () => {
      clearPending()
      if (data) setEdits(data.edits)
    },
  })
  const order = data ? tabOrder(data, edits) : []
  const [panel, setPanel] = useState<string>('0')
  const [selected, setSelected] = useState<Selection | null>(null)
  const [namesOpen, setNamesOpen] = useState(false)
  const [adding, setAdding] = useState<AddTarget | null>(null)
  if (isLoading) return <LoadingBlock />
  if (!data) return <p className="text-muted-foreground">{error?.message ?? t('list.empty')}</p>

  const hidden = hiddenTabs(data, edits)
  const tabOf = (p: number) => data.tabs.find((x) => x.panel === p)
  const setItem = (id: string, change: Partial<MenuItemEdit>) =>
    setEdits((e) => ({ ...e, items: { ...e.items, [id]: { ...e.items?.[id], ...change } } }))
  const move = (i: number, delta: number) => {
    const next = order.slice()
    const j = i + delta
    if (j < 0 || j >= next.length) return
    ;[next[i], next[j]] = [next[j], next[i]]
    setEdits((e) => ({ ...e, tab_order: next }))
  }
  const toggleTab = (p: number) => {
    const now = hidden.includes(p) ? hidden.filter((x) => x !== p) : [...hidden, p]
    if (now.length >= order.length) return toast.error(t('menus.lastTab'))
    setEdits((e) => ({ ...e, tabs_hidden: now }))
  }
  // the panels the screen shows: the tabs in the bar's order, then the sub menus
  const panels = [...order, ...data.tabs.filter((x) => x.sub).map((x) => x.panel)]
  const items = panelItems(data, edits, panel)
  const item = items.find((it) => it.id === selected?.id && cellOf(it, edits.items?.[it.id])) ?? null
  const page = item && selected?.page ? (item.pages.find((p) => p.key === selected.page) ?? null) : null
  const problems = gridProblems(data, panel, edits)
  const everyItem = allItems(data, edits)
  const usedBy = (slot: string) => everyItem.filter((it) => it.pictures.some((p) => p.slot === slot))
  const pictureOf = (slot: string) => everyItem.flatMap((it) => it.pictures).find((p) => p.slot === slot)
  const panelName = (p: number) => {
    const tab = tabOf(p)
    return tab?.sub ? `› ${tab.text}` : shownName(edits.tab_names?.[String(p)], uiLang) || tab?.text || String(p)
  }
  const dropPending = (match: (slot: string) => boolean) =>
    setPending((all) => {
      const next = { ...all }
      for (const slot of Object.keys(next))
        if (match(slot)) {
          const old = next[slot]
          if (old !== 'remove') URL.revokeObjectURL(old.url)
          delete next[slot]
        }
      return next
    })
  // a free place clicked: an item of this tab the user deleted comes back there, another item gets a copy there
  const addItem = (source: MenuSource, at: { col: number; row: number }) => {
    const size = source.item.cell!
    if (!source.page && source.id.split(':')[0] === panel && edits.items?.[source.id]?.hidden) {
      setItem(source.id, { hidden: false, ...placeAt(data, edits, panel, at.col, at.row, size.cols, size.rows, source.id) })
      setSelected({ id: source.id, page: null })
      return
    }
    const id = `${panel}:${nextCopyTile(data, edits)}`
    const place = placeAt(data, edits, panel, at.col, at.row, size.cols, size.rows)
    setEdits((e) => ({ ...e, copies: { ...e.copies, [id]: source.id }, items: { ...e.items, [id]: { ...place } } }))
    setSelected({ id, page: null })
    toast.success(t('menus.copied', { tab: panelName(Number(panel)) }))
  }
  // an empty square of an item clicked: a new page that does what the source does, after the item's pages
  const addPage = (target: MenuItem, source: MenuSource) => {
    const e = edits.items?.[target.id]
    const tile = target.tiles[0]
    const n = nextPage(target)
    setItem(target.id, { new_pages: { ...e?.new_pages, [n]: source.id }, pages: { ...e?.pages, [tile]: [...shownPages(target, e, tile), n] } })
    setSelected({ id: target.id, page: `${tile}.${n}` })
  }
  // an item deleted: a copy goes for good, a game item is hidden in the game (Restore brings it back)
  const deleteItem = (it: MenuItem) => {
    if (it.copy_of) {
      setEdits((e) => {
        const copies = { ...e.copies }
        delete copies[it.id]
        const its = { ...e.items }
        delete its[it.id]
        return { ...e, copies, items: its }
      })
      dropPending((slot) => slot === `anim/${it.id}` || slot.startsWith(`page/${it.id}.`))
    } else setItem(it.id, { hidden: true })
    setSelected(null)
  }
  // a page deleted: the next ones take its place (a page the user added goes for good)
  const deletePage = (it: MenuItem, pg: MenuPage) => {
    const e = edits.items?.[it.id]
    const added = { ...e?.new_pages }
    delete added[pg.n]
    const titles = { ...e?.page_titles }
    delete titles[pg.key]
    setItem(it.id, { pages: { ...e?.pages, [pg.tile]: shownPages(it, e, pg.tile).filter((n) => n !== pg.n) }, new_pages: added, page_titles: titles })
    if (pg.picture) dropPending((slot) => slot === pg.picture!.slot)
    setSelected({ id: it.id, page: null })
  }
  const setPendingSlot = (slot: string, p: Pending | null) =>
    setPending((all) => {
      const old = all[slot]
      if (old && old !== 'remove') URL.revokeObjectURL(old.url)
      const next = { ...all }
      if (p === null) delete next[slot]
      else next[slot] = p
      return next
    })
  // what can be added: the game's items of every tab and sub menu
  const all = gameSources(data)
  const sources = panels
    .map((p) => [panelName(p), distinctSources(Object.values(all).filter((src) => src.id.split(':')[0] === String(p)))] as [string, MenuSource[]])
    .filter(([, list]) => list.length)
  const addTarget = adding?.kind === 'page' ? (items.find((it) => it.id === adding.id) ?? null) : null

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap justify-between gap-x-4 gap-y-3">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <h1 className="text-2xl font-semibold">{t('menus.title')}</h1>
            <OriginalBadge edited={data.edited} />
          </div>
          <EntryDates entry={{ created_at: null, updated_at: data.updated_at }} />
          <p className="mt-1 max-w-3xl text-sm text-muted-foreground">{t('menus.intro')}</p>
        </div>
        <EditActions edited={data.edited} entity={entity} />
      </div>

      <Section
        title={t('menus.tabs')}
        description={t('menus.tabsHint')}
        action={
          <Button variant="outline" size="sm" onClick={() => setNamesOpen(true)}>
            <Languages /> {t('menus.tabNames')}
          </Button>
        }
      >
        <ul className="divide-y">
          {order.map((p, i) => {
            const tab = tabOf(p)
            const off = hidden.includes(p)
            return (
              <li key={p} className="flex flex-wrap items-center gap-2 py-2">
                <div className="flex gap-1">
                  <Button variant="outline" size="icon" disabled={i === 0} onClick={() => move(i, -1)} aria-label={t('menus.moveUp')}>
                    <ChevronUp />
                  </Button>
                  <Button variant="outline" size="icon" disabled={i === order.length - 1} onClick={() => move(i, 1)} aria-label={t('menus.moveDown')}>
                    <ChevronDown />
                  </Button>
                </div>
                <span className={cn('w-40 truncate text-sm font-medium', off && 'text-muted-foreground line-through')}>{tab?.text}</span>
                {shownName(edits.tab_names?.[String(p)], uiLang) && (
                  <span className="truncate text-sm text-muted-foreground">→ {shownName(edits.tab_names?.[String(p)], uiLang)}</span>
                )}
                {p === data.home && <Badge variant="secondary" className="font-normal">{t('menus.homeTab')}</Badge>}
                <div className="ml-auto">
                  <HideButton variant="outline" hidden={off} onToggle={() => toggleTab(p)} hideHint={t('menus.hideTabHint')} showHint={t('menus.showTabHint')} />
                </div>
              </li>
            )
          })}
        </ul>
      </Section>

      <NamesDialog open={namesOpen} onOpenChange={setNamesOpen} title={t('menus.tabNames')} description={t('menus.tabNamesHint')} width="full">
        <NamesGrid
          kind="menu"
          title={t('menus.tabNames')}
          columns={order.map(String)}
          labels={Object.fromEntries(order.map((p) => [String(p), tabOf(p)?.text ?? String(p)]))}
          languages={data.languages}
          original={Object.fromEntries(order.map((p) => [String(p), gameNames[tabOf(p)?.key ?? ''] ?? {}]))}
          names={edits.tab_names ?? {}}
          setNames={(n) => setEdits((x) => ({ ...x, tab_names: n }))}
          limit={TEXT_MAX}
        />
      </NamesDialog>

      <Section title={t('menus.items')} description={t('menus.itemsHint')}>
        <div className="space-y-4">
          <Tabs value={panel} onValueChange={(v) => (setPanel(v), setSelected(null))}>
            <TabsList className="h-auto flex-wrap">
              {panels.map((p) => (
                <TabsTrigger key={p} value={String(p)} className={cn(hidden.includes(p) && 'text-muted-foreground line-through')}>
                  {panelName(p)}
                </TabsTrigger>
              ))}
            </TabsList>
          </Tabs>
          <MenuGrid
            data={data}
            items={items}
            edits={edits}
            pending={pending}
            selected={selected}
            onSelect={setSelected}
            onAddItem={(col, row) => setAdding({ kind: 'item', col, row })}
            onAddPage={(id) => setAdding({ kind: 'page', id })}
            lang={uiLang}
          />
          <GridLegend />
          {(problems.holes > 0 || problems.overlaps > 0) && (
            <div className="space-y-1 text-sm text-amber-600 dark:text-amber-400">
              {problems.holes > 0 && (
                <p className="flex items-center gap-2">
                  <AlertTriangle className="size-4 shrink-0" /> {t('menus.holes', { count: problems.holes })}
                </p>
              )}
              {problems.overlaps > 0 && (
                <p className="flex items-center gap-2">
                  <AlertTriangle className="size-4 shrink-0" /> {t('menus.overlaps')}
                </p>
              )}
            </div>
          )}
        </div>
      </Section>

      <AddDialog
        open={!!adding}
        title={
          adding?.kind === 'item'
            ? t('menus.addTitle', { col: adding.col + 1, row: adding.row + 1 })
            : t('menus.addPageTitle', { name: addTarget ? shownName(edits.items?.[addTarget.id]?.title, uiLang) || addTarget.text : '' })
        }
        description={adding?.kind === 'item' ? t('menus.addHint') : t('menus.addPageHint')}
        onClose={() => setAdding(null)}
        sources={sources}
        edits={edits}
        pending={pending}
        lang={uiLang}
        onPick={(source) => {
          if (adding?.kind === 'item') addItem(source, adding)
          else if (addTarget) addPage(addTarget, source)
        }}
      />

      {item && (
        <OptionEditor
          key={`${item.id}/${page?.key ?? ''}`}
          lang={uiLang}
          gameNames={gameNames}
          data={data}
          edits={edits}
          clean={clean}
          panel={panel}
          item={item}
          page={page}
          edit={edits.items?.[item.id]}
          setItem={(c) => setItem(item.id, c)}
          pending={pending}
          setPending={setPendingSlot}
          usedBy={usedBy}
          pictureOf={pictureOf}
          sourceName={item.copy_of ? (all[item.copy_of] ? sourceLook(all[item.copy_of]).text : item.copy_of) : null}
          onDelete={() => (page ? deletePage(item, page) : deleteItem(item))}
        />
      )}
    </div>
  )
}

/** The names of something in every language, in a dialog (the screen keeps them until Save). */
function NamesDialog({
  open,
  onOpenChange,
  title,
  description,
  width = 'lg',
  children,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
  title: ReactNode
  description: ReactNode
  width?: DialogWidth
  children: ReactNode
}) {
  const { t } = useI18n()
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent width={width}>
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
          <DialogDescription>{description}</DialogDescription>
        </DialogHeader>
        <div className="min-h-0 flex-1 overflow-auto">{children}</div>
        <DialogFooter>
          <Button onClick={() => onOpenChange(false)}>{t('common.close')}</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

/** The address of a picture as the game will draw it: the pending one, the user's saved one or the game's (a copy
 * without one of its own: its original's). */
function pictureUrl(pic: MenuPicture, all: Record<string, Pending>): string | null {
  const pending = all[pic.slot]
  if (pending && pending !== 'remove') return pending.url
  const own = pending === 'remove' ? null : pic.version
  if (own === null && pic.fallback) return pictureUrl(pic.fallback, all)
  if ((pic.animated || pic.empty || pic.copy) && own === null) return null
  return `/api/menus/main/picture?slot=${encodeURIComponent(pic.slot)}${own === null ? '&game_only=true' : `&v=${own}`}`
}

/** The tab or sub menu as the game lays it out: 4 columns x 3 rows, each item at its place (the pictures are held to
 * the right, as the game draws them). A free place shows + (add an item); each item has its options as small squares
 * at the bottom right (the item itself, its pages, + for a new page). */
function MenuGrid({
  data,
  items,
  edits,
  pending,
  selected,
  onSelect,
  onAddItem,
  onAddPage,
  lang,
}: {
  data: MenuDetail
  items: MenuItem[]
  edits: MenuEdits
  pending: Record<string, Pending>
  selected: Selection | null
  onSelect: (s: Selection) => void
  /** a free place clicked: put an item there */
  onAddItem: (col: number, row: number) => void
  /** an empty square of an item clicked: add a page to it */
  onAddPage: (id: string) => void
  /** the language the screen shows names in */
  lang: string
}) {
  const { t } = useI18n()
  const { columns, rows } = data.grid
  // the game's units: a column is 284 wide (278 + 6 of gap), a row 142 (136 + 6)
  const width = columns * 284 - 6
  const height = rows * 142 - 6
  const shown = items.map((it) => ({ it, cell: cellOf(it, edits.items?.[it.id]) })).filter((x) => x.cell)
  return (
    // the padding: room for the ring of a selected item at the edges
    <div className="rounded-lg border bg-muted/40 p-2">
      <div className="relative w-full" style={{ aspectRatio: `${width} / ${height}` }}>
        {Array.from({ length: columns * rows }, (_, i) => {
          const col = i % columns
          const row = Math.floor(i / columns)
          // the places under an item are covered by it: only the free ones can be clicked
          return (
            <button
              key={i}
              type="button"
              onClick={() => onAddItem(col, row)}
              title={t('menus.addHere')}
              aria-label={t('menus.addHere')}
              className="group absolute flex items-center justify-center rounded-sm border border-dashed border-muted-foreground/20 transition-colors hover:border-primary/60 hover:bg-primary/5"
              style={{ left: `${((col * 284) / width) * 100}%`, top: `${((row * 142) / height) * 100}%`, width: `${(278 / width) * 100}%`, height: `${(136 / height) * 100}%` }}
            >
              <Plus className="size-6 text-primary opacity-0 transition-opacity group-hover:opacity-100" />
            </button>
          )
        })}
        {shown.map(({ it, cell }) => {
          const c = cell!
          const edit = edits.items?.[it.id]
          const pic = it.pictures[0]
          const url = pic ? pictureUrl(pic, pending) : null
          const name = shownName(edit?.title, lang) || it.text
          const options = itemOptions(it, edit)
          const isSelected = selected?.id === it.id
          return (
            <div
              key={it.id}
              role="button"
              tabIndex={0}
              onClick={() => onSelect({ id: it.id, page: null })}
              onKeyDown={(e) => (e.key === 'Enter' || e.key === ' ') && onSelect({ id: it.id, page: null })}
              title={name}
              className={cn(
                'absolute cursor-pointer overflow-hidden rounded-sm border bg-neutral-900 text-left shadow-sm transition-shadow hover:ring-2 hover:ring-primary/50',
                isSelected && 'z-10 ring-2 ring-primary',
              )}
              style={{
                left: `${((c.col * 284) / width) * 100}%`,
                top: `${((c.row * 142) / height) * 100}%`,
                width: `${((c.cols * 284 - 6) / width) * 100}%`,
                height: `${((c.rows * 142 - 6) / height) * 100}%`,
              }}
            >
              {url ? (
                <img src={url} alt="" className="absolute inset-0 size-full object-cover object-right" />
              ) : (
                <span className="absolute inset-0 flex items-center justify-center text-xs text-neutral-400">{pic?.animated ? t('menus.animation') : ''}</span>
              )}
              <span className="absolute top-1 left-2 max-w-[80%] truncate text-xs font-semibold text-white drop-shadow">{name}</span>
              {it.tiles.length > 1 && (
                <span className="absolute top-1 right-1 flex items-center gap-0.5 rounded bg-black/60 px-1 text-[10px] text-white" title={t('menus.itemHint', { tiles: it.tiles.length })}>
                  <Layers className="size-3" /> {it.tiles.length}
                </span>
              )}
              <OptionSquares
                canAdd={!it.continue_place}
                options={options}
                names={options.map((p) => (p ? shownName(edit?.page_titles?.[p.key], lang) || p.text : name))}
                selected={isSelected ? (selected?.page ?? null) : undefined}
                onSelect={(key) => onSelect({ id: it.id, page: key })}
                onAdd={() => onAddPage(it.id)}
              />
            </div>
          )
        })}
      </div>
    </div>
  )
}

/** An item's options at its bottom right: one square each (the item itself first, then its pages, as the game's dots)
 * and + up to MAX_OPTIONS. */
function OptionSquares({
  canAdd,
  options,
  names,
  selected,
  onSelect,
  onAdd,
}: {
  /** + for new options (not on a place the game fills by itself) */
  canAdd: boolean
  options: (MenuPage | null)[]
  names: string[]
  /** the option open (null = the item itself; undefined = another item is open) */
  selected: string | null | undefined
  onSelect: (page: string | null) => void
  onAdd: () => void
}) {
  const { t } = useI18n()
  const empty = canAdd ? Math.max(0, MAX_OPTIONS - options.length) : 0
  const square = 'flex size-5 items-center justify-center rounded-sm border border-white/30 bg-black/70 transition-colors hover:border-white'
  return (
    <div className="absolute right-1 bottom-1 flex gap-1" onClick={(e) => e.stopPropagation()} onKeyDown={(e) => e.stopPropagation()}>
      {options.map((p, i) => {
        const key = p?.key ?? null
        const on = selected === key
        return (
          <button
            key={key ?? 'main'}
            type="button"
            title={i === 0 ? t('menus.mainOption', { name: names[i] }) : t('menus.optionN', { n: i + 1, name: names[i] })}
            aria-label={names[i]}
            onClick={() => onSelect(key)}
            className={cn(square, on && 'border-primary bg-primary')}
          >
            <span className={cn('size-2 rounded-full', on ? 'bg-primary-foreground' : 'bg-white')} />
          </button>
        )
      })}
      {Array.from({ length: empty }, (_, i) => (
        <button key={`add${i}`} type="button" title={t('menus.addOption')} aria-label={t('menus.addOption')} onClick={onAdd} className={cn(square, 'text-white/70 hover:text-white')}>
          <Plus className="size-3" />
        </button>
      ))}
    </div>
  )
}

/** What the marks on the grid mean. */
function GridLegend() {
  const { t } = useI18n()
  return (
    <div className="flex flex-wrap gap-x-6 gap-y-1 text-xs text-muted-foreground">
      <span className="flex items-center gap-1.5">
        <Plus className="size-3.5" /> {t('menus.legendAdd')}
      </span>
      <span className="flex items-center gap-1.5">
        <span className="flex size-3.5 items-center justify-center rounded-sm border border-muted-foreground/60">
          <span className="size-1.5 rounded-full bg-foreground" />
        </span>
        {t('menus.legendOptions')}
      </span>
      <span className="flex items-center gap-1.5">
        <Layers className="size-3.5" /> {t('menus.legendVersions')}
      </span>
    </div>
  )
}

/** The sources of a tab, each thing it does once: the items, then the pages that do something none of them does (the
 * same page is in several items and in each version of an item). */
function distinctSources(list: MenuSource[]): MenuSource[] {
  const key = (src: MenuSource) => {
    const look = sourceLook(src)
    return `${look.destination}|${look.text}`
  }
  const seen = new Set<string>()
  const once = (src: MenuSource) => {
    if (seen.has(key(src))) return false
    seen.add(key(src))
    return true
  }
  const items = list.filter((src) => !src.page && once(src))
  return [...items, ...list.filter((src) => src.page && once(src))]
}

/** A text to search in: lower case and without accents. */
const fold = (text: string) => text.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase()

/** The game's items of every tab and sub menu, with a search (the app's add dialog, PickerDialog): the one picked
 * goes to the free place (a new item) or into the item (a new page). */
function AddDialog({
  open,
  title,
  description,
  onClose,
  sources,
  edits,
  pending,
  lang,
  onPick,
}: {
  open: boolean
  title: string
  description: string
  onClose: () => void
  /** [tab name, its items and their pages] */
  sources: [string, MenuSource[]][]
  edits: MenuEdits
  pending: Record<string, Pending>
  lang: string
  onPick: (source: MenuSource) => void
}) {
  const { t } = useI18n()
  const [query, setQuery] = useState('')
  const itemName = (it: MenuItem) => shownName(edits.items?.[it.id]?.title, lang) || it.text
  const name = (src: MenuSource) => (src.page ? sourceLook(src).text : itemName(src.item))
  const q = fold(query.trim())
  const byId = Object.fromEntries(sources.flatMap(([, list]) => list.map((src) => [src.id, src])))
  // a tab's name finds all its items, an item's or page's name finds it in every tab; a page under its item
  const groups: PickerGroup<string>[] = sources.map(([tab, list]) => ({
    label: tab,
    items: list
      .filter((src) => !q || fold(tab).includes(q) || fold(name(src)).includes(q))
      .map((src) => {
        const pic = src.page ? sourceLook(src).picture : src.item.pictures[0]
        const url = pic ? pictureUrl(pic, pending) : null
        const n = src.page ? src.item.pages.filter((p) => p.tile === src.page!.tile).findIndex((p) => p.key === src.page!.key) + 2 : 0
        return {
          key: src.id,
          icon: url ? <img src={url} alt="" className="h-9 w-16 rounded-sm bg-neutral-900 object-cover object-right" /> : <Copy className="size-4 text-muted-foreground" />,
          title: name(src),
          subtitle: src.page ? t('menus.addPageOf', { n, name: itemName(src.item) }) : undefined,
        }
      }),
  }))
  const close = () => {
    setQuery('')
    onClose()
  }
  return (
    <PickerDialog
      open={open}
      onOpenChange={(o) => !o && close()}
      title={title}
      description={description}
      placeholder={t('menus.addSearch')}
      query={query}
      onQuery={setQuery}
      groups={groups}
      everyItem
      empty={t('menus.addNone')}
      actionLabel={t('menus.addPut')}
      onPick={(id) => {
        const it = byId[id]
        if (it) onPick(it)
        close()
      }}
    />
  )
}

const POSITIONS = [0, 1, 2, 3]

/** The option open: the item itself (its place and size, its pictures) or one of its pages (its own picture); both
 * with their names (a dialog) and Delete. */
function OptionEditor({
  lang,
  gameNames,
  data,
  edits,
  clean,
  panel,
  item,
  page,
  edit,
  setItem,
  pending,
  setPending,
  usedBy,
  pictureOf,
  sourceName,
  onDelete,
}: {
  lang: string
  gameNames: MenuNames
  data: MenuDetail
  edits: MenuEdits
  /** the edits as they will be saved (the pictures' previews need them) */
  clean: MenuEdits
  panel: string
  item: MenuItem
  /** the page open (null = the item itself) */
  page: MenuPage | null
  edit: MenuItemEdit | undefined
  setItem: (change: Partial<MenuItemEdit>) => void
  pending: Record<string, Pending>
  setPending: (slot: string, p: Pending | null) => void
  usedBy: (slot: string) => MenuItem[]
  /** a picture of the menu by its slot */
  pictureOf: (slot: string) => MenuPicture | undefined
  /** the name of a copy's original (an item or a page) */
  sourceName: string | null
  onDelete: () => void
}) {
  const { t } = useI18n()
  const [namesOpen, setNamesOpen] = useState(false)
  const { columns, rows } = data.grid
  const itemName = shownName(edit?.title, lang) || item.text
  const options = itemOptions(item, edit)
  const index = page ? options.findIndex((p) => p?.key === page.key) : 0
  const name = page ? shownName(edit?.page_titles?.[page.key], lang) || page.text : itemName
  const renamable = page ? !!page.title_key : item.renamable && !!item.title_key
  const description = page
    ? t('menus.optionOf', { n: index + 1, name: itemName })
    : item.copy_of
      ? t('menus.copyOf', { name: sourceName ?? item.copy_of })
      : item.tiles.length > 1
        ? t('menus.itemHint', { tiles: item.tiles.length })
        : t('menus.mainOptionHint')
  const actions = (
    <div className="flex flex-wrap gap-2">
      {renamable && (
        <Button variant="outline" size="sm" onClick={() => setNamesOpen(true)}>
          <Languages /> {t('menus.names')}
        </Button>
      )}
      {/* the item at the continue place stays (see menus.continuePlace) */}
      {(page || !item.continue_place) && (
        <Button variant="outline" size="sm" onClick={onDelete} title={page ? t('menus.deletePageHint') : t('menus.deleteItemHint')}>
          <Trash2 /> {t('common.delete')}
        </Button>
      )}
    </div>
  )
  return (
    <Section title={name} description={description} action={actions}>
      {item.continue_place && (
        <p className="mb-4 flex items-start gap-2 text-sm text-amber-600 dark:text-amber-400">
          <AlertTriangle className="mt-0.5 size-4 shrink-0" /> {t('menus.continuePlace')}
        </p>
      )}
      {page ? (
        <PagePicture page={page} pending={pending} setPending={setPending} edits={clean} pictureOf={pictureOf} />
      ) : (
        <ItemBody data={data} edits={edits} panel={panel} item={item} setItem={setItem} pending={pending} setPending={setPending} usedBy={usedBy} clean={clean} columns={columns} rows={rows} />
      )}
      {renamable && (
        <NamesDialog open={namesOpen} onOpenChange={setNamesOpen} title={t('menus.namesOf', { name })} description={t('menus.namesHint')}>
          {page ? (
            <NamesGrid
              kind="menu"
              title={t('menus.namesOf', { name })}
              columns={[page.key]}
              labels={{ [page.key]: t('menus.itemName') }}
              languages={data.languages}
              original={{ [page.key]: gameNames[page.title_key ?? ''] ?? {} }}
              names={edit?.page_titles?.[page.key] ? { [page.key]: edit.page_titles[page.key] } : {}}
              setNames={(n) => setItem({ page_titles: { ...edit?.page_titles, [page.key]: n[page.key] ?? {} } })}
              limit={TEXT_MAX}
            />
          ) : (
            <NamesGrid
              kind="menu"
              title={t('menus.namesOf', { name })}
              columns={['title']}
              labels={{ title: t('menus.itemName') }}
              languages={data.languages}
              original={{ title: gameNames[item.title_key ?? ''] ?? {} }}
              names={edit?.title ? { title: edit.title } : {}}
              setNames={(n) => setItem({ title: n.title ?? {} })}
              limit={TEXT_MAX}
            />
          )}
        </NamesDialog>
      )}
    </Section>
  )
}

/** The item itself: its place and size (only where it covers no other item) and its pictures. */
function ItemBody({
  data,
  edits,
  panel,
  item,
  setItem,
  pending,
  setPending,
  usedBy,
  clean,
  columns,
  rows,
}: {
  data: MenuDetail
  edits: MenuEdits
  panel: string
  item: MenuItem
  setItem: (change: Partial<MenuItemEdit>) => void
  pending: Record<string, Pending>
  setPending: (slot: string, p: Pending | null) => void
  usedBy: (slot: string) => MenuItem[]
  clean: MenuEdits
  columns: number
  rows: number
}) {
  const { t } = useI18n()
  const cell = cellOf(item, edits.items?.[item.id])
  // the values that keep the item inside the grid and off the other items (the current one always stays)
  const choices = (k: 'col' | 'row' | 'cols' | 'rows', values: number[]) =>
    cell ? values.filter((v) => v === cell[k] || fitsAt(data, edits, panel, item.id, { ...cell, [k]: v })) : []
  return (
    <div className="grid gap-6 lg:grid-cols-[20rem_minmax(0,1fr)]">
      <div className="space-y-4">
        {!item.renamable && <p className="text-sm text-muted-foreground">{t('menus.noName')}</p>}
        {cell && !item.continue_place && (
          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1.5">
              <Label>{t('menus.column')}</Label>
              <Stepper value={cell.col} options={choices('col', POSITIONS.slice(0, columns))} onChange={(v) => v !== undefined && setItem({ ...cell, col: v })} label={(v) => String(v + 1)} />
            </div>
            <div className="space-y-1.5">
              <Label>{t('menus.row')}</Label>
              <Stepper value={cell.row} options={choices('row', POSITIONS.slice(0, rows))} onChange={(v) => v !== undefined && setItem({ ...cell, row: v })} label={(v) => String(v + 1)} />
            </div>
            <div className="space-y-1.5">
              <Label>{t('menus.width')}</Label>
              <Stepper value={cell.cols} options={choices('cols', [1, 2, 3, 4].slice(0, columns))} onChange={(v) => v !== undefined && setItem({ ...cell, cols: v })} label={(v) => t('menus.columns', { count: v })} />
            </div>
            <div className="space-y-1.5">
              <Label>{t('menus.height')}</Label>
              <Stepper value={cell.rows} options={choices('rows', [1, 2, 3].slice(0, rows))} onChange={(v) => v !== undefined && setItem({ ...cell, rows: v })} label={(v) => t('menus.rows', { count: v })} />
            </div>
            <p className="col-span-2 text-xs text-muted-foreground">{t('menus.placeHint')}</p>
          </div>
        )}
      </div>
      <div className="space-y-3">
        <Label>{t('menus.pictures')}</Label>
        {item.pictures.length ? (
          <div className="grid gap-4 sm:grid-cols-2">
            {item.pictures.map((pic) => (
              <PictureCard
                key={pic.slot}
                pic={pic}
                all={pending}
                setPending={(p) => setPending(pic.slot, p)}
                others={usedBy(pic.slot).filter((x) => x.id !== item.id)}
                edits={clean}
                hint={pic.copy ? t('menus.copyPictureHint') : undefined}
              />
            ))}
          </div>
        ) : (
          <p className="text-sm text-muted-foreground">{t('menus.noPictures')}</p>
        )}
      </div>
    </div>
  )
}

/** A page: its own picture (else the one it shares, or none). */
function PagePicture({
  page,
  pending,
  setPending,
  edits,
  pictureOf,
}: {
  page: MenuPage
  pending: Record<string, Pending>
  setPending: (slot: string, p: Pending | null) => void
  edits: MenuEdits
  pictureOf: (slot: string) => MenuPicture | undefined
}) {
  const { t } = useI18n()
  const shared = page.file_slot ? pictureOf(page.file_slot) : undefined
  if (!page.picture) return <p className="text-sm text-muted-foreground">{t('menus.noPictures')}</p>
  return (
    <div className="max-w-xl space-y-1.5">
      <Label>{t('menus.pageOwnPicture')}</Label>
      <PictureCard
        pic={page.picture}
        all={pending}
        setPending={(p) => setPending(page.picture!.slot, p)}
        others={[]}
        edits={edits}
        fallback={shared ? pictureUrl(shared, pending) : null}
        hint={page.picture.empty ? t('menus.pageNoPicture') : t('menus.pageSharedHint', { name: page.file ?? '' })}
      />
    </div>
  )
}

/** One picture of the item: as the game will draw it (the user's picture fitted to the part the game shows, with the
 * game's fade), the click-or-drop box of the crest (copied from TeamCrest) and Replace / Remove. */
function PictureCard({
  pic,
  all,
  setPending,
  others,
  edits,
  fallback,
  hint,
}: {
  pic: MenuPicture
  /** the pictures chosen and not saved yet, by slot */
  all: Record<string, Pending>
  setPending: (p: Pending | null) => void
  /** the edits on screen (the preview needs the copies and pages not saved yet) */
  edits: MenuEdits
  others: MenuItem[]
  /** what shows without a picture of its own (a page: the picture it shares) */
  fallback?: string | null
  /** the text under the picture in place of its size */
  hint?: ReactNode
}) {
  const { t } = useI18n()
  const input = useRef<HTMLInputElement>(null)
  const [busy, setBusy] = useState(false)
  const pending = all[pic.slot]
  const hasOwn = pending === 'remove' ? false : !!pending || pic.version !== null
  const url = fallback !== undefined && !hasOwn ? fallback : pictureUrl(pic, all)
  const pick = async (file: File) => {
    setBusy(true)
    try {
      const data = await readPicture(file)
      const shown = await api.menuPreview(pic.slot, data, edits)
      setPending({ data, url: URL.createObjectURL(shown) })
    } catch (e) {
      toast.error((e as Error).message)
    } finally {
      setBusy(false)
    }
  }
  return (
    <div className="space-y-2">
      <div
        className="flex cursor-pointer items-center justify-center overflow-hidden rounded-lg border border-dashed bg-[repeating-conic-gradient(var(--muted)_0_25%,transparent_0_50%)] bg-[length:16px_16px]"
        style={{ aspectRatio: `${pic.size[0]} / ${pic.size[1]}` }}
        onClick={() => input.current?.click()}
        onDragOver={(e) => e.preventDefault()}
        onDrop={(e) => {
          e.preventDefault()
          const f = e.dataTransfer.files[0]
          if (f) void pick(f)
        }}
        title={t('image.clickOrDrop')}
      >
        {busy ? (
          <Loader2 className="animate-spin" />
        ) : url ? (
          <img src={url} alt="" className="size-full object-contain" />
        ) : (
          <span className="flex flex-col items-center gap-2 text-sm text-muted-foreground">
            <Upload /> {t('image.clickOrDrop')}
          </span>
        )}
      </div>
      <input
        ref={input}
        type="file"
        accept="image/png,image/jpeg,image/webp,image/bmp,image/gif"
        className="hidden"
        onChange={(e) => {
          const file = e.target.files?.[0]
          e.target.value = ''
          if (file) void pick(file)
        }}
      />
      <p className="text-xs break-words text-muted-foreground">
        {hint ? (
          hint
        ) : pic.animated ? (
          <span className="inline-flex items-center gap-1">
            <Sparkles className="size-3" /> {t('menus.animatedHint')}
          </span>
        ) : (
          t('menus.pictureSize', { name: pic.name ?? '', width: pic.size[0], height: pic.size[1] })
        )}
      </p>
      {others.length > 0 && <p className="text-xs text-muted-foreground">{t('menus.sharedPicture', { items: others.map((o) => o.text).join(', ') })}</p>}
      {pending && <p className="text-xs text-amber-600 dark:text-amber-400">{t(pending === 'remove' ? 'menus.pictureRemovePending' : 'menus.picturePending')}</p>}
      <div className="flex justify-end gap-2">
        <Button variant="outline" size="sm" disabled={busy} onClick={() => input.current?.click()}>
          <Upload /> {t('common.replace')}
        </Button>
        {hasOwn && (
          <Button variant="outline" size="sm" onClick={() => setPending(pic.version !== null ? 'remove' : null)}>
            <Trash2 /> {t('common.remove')}
          </Button>
        )}
      </div>
    </div>
  )
}
