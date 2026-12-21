import { ArrowDown, ArrowUp, ChevronLeft, ChevronRight, ChevronsUpDown, Search, X } from 'lucide-react'
import { createContext, useContext, useEffect, useRef, useState, type ReactNode } from 'react'
import { useSearchParams } from 'react-router-dom'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { TableHead } from '@/components/ui/table'
import { useI18n } from '@/i18n'
import { cn } from '@/lib/utils'

export const ALL = 'all'
export const PAGE_SIZES = [25, 50, 100]
const LIST_KEYS = ['page', 'size', 'sort', 'dir'] as const

/** The state of a list lives in the URL (?q=…&league=…&sort=…&page=…): reload, back/forward and a copied link
 * open the same page. Every filter, the sort and the page go to the backend as they are. */
export function useListState<K extends string>(filters: readonly K[]) {
  const [params, setParams] = useSearchParams()
  const values = Object.fromEntries(filters.map((k) => [k, params.get(k) ?? ''])) as Record<K, string>
  const page = Math.max(1, Number(params.get('page')) || 1)
  const size = PAGE_SIZES.includes(Number(params.get('size'))) ? Number(params.get('size')) : 50
  const sort = params.get('sort') ?? ''
  const dir = params.get('dir') ?? ''

  const update = (changes: Record<string, string | number | null>, resetPage = true) =>
    setParams(
      (p) => {
        const next = new URLSearchParams(p)
        for (const [k, v] of Object.entries(changes)) {
          if (v === null || v === '' || v === ALL) next.delete(k)
          else next.set(k, String(v))
        }
        if (resetPage && !('page' in changes)) next.delete('page')
        return next
      },
      { replace: true },
    )

  const active = filters.some((k) => values[k] !== '')
  const clear = () =>
    setParams(
      (p) => {
        const next = new URLSearchParams()
        for (const k of LIST_KEYS) if (k !== 'page' && p.get(k)) next.set(k, p.get(k)!)
        return next
      },
      { replace: true },
    )
  /** The parameters sent to the backend. */
  const request = { ...Object.fromEntries(filters.map((k) => [k, values[k] || undefined])), page, size, sort: sort || undefined, dir: dir || undefined }
  return { values, page, size, sort, dir, update, active, clear, request }
}

/** How long the search waits after the last key before it searches. */
const SEARCH_DELAY = 800

/** `true` while the list's rows are on the way: every filter of the FilterBar is disabled. */
const FiltersBusy = createContext(false)

/** Search box that writes to the URL a moment after typing stops, with a clear button at the end. While the list
 * loads it is read-only (it keeps the focus, so typing goes on when the rows are in). */
export function SearchInput({ value, onChange, placeholder, className = 'w-64' }: { value: string; onChange: (v: string) => void; placeholder: string; className?: string }) {
  const { t } = useI18n()
  const busy = useContext(FiltersBusy)
  const [text, setText] = useState(value)
  useEffect(() => setText(value), [value])
  useEffect(() => {
    if (text === value) return
    const id = setTimeout(() => onChange(text), SEARCH_DELAY)
    return () => clearTimeout(id)
  }, [text]) // eslint-disable-line react-hooks/exhaustive-deps
  const clear = () => {
    setText('')
    if (value) onChange('')
  }
  return (
    <div className={cn('relative', className)}>
      <Search className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" />
      <Input
        type="text"
        value={text}
        readOnly={busy}
        aria-busy={busy}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => e.key === 'Escape' && text && (e.preventDefault(), clear())}
        placeholder={placeholder}
        className={cn('w-full pr-8 pl-8', busy && 'cursor-not-allowed opacity-50')}
      />
      {text && (
        <button
          type="button"
          disabled={busy}
          onClick={clear}
          aria-label={t('list.clearSearch')}
          className="absolute top-1/2 right-1.5 flex size-5 -translate-y-1/2 items-center justify-center rounded-sm text-muted-foreground hover:text-foreground disabled:pointer-events-none disabled:opacity-50"
        >
          <X className="size-3.5" />
        </button>
      )}
    </div>
  )
}

export interface FilterOption {
  value: string
  label: string
}

export function FilterSelect({ value, onChange, options, allLabel, className = 'w-48' }: { value: string; onChange: (v: string) => void; options: FilterOption[]; allLabel: string; className?: string }) {
  const busy = useContext(FiltersBusy)
  return (
    <Select value={value || ALL} onValueChange={onChange} disabled={busy}>
      <SelectTrigger className={className}>
        <SelectValue />
      </SelectTrigger>
      <SelectContent>
        <SelectItem value={ALL}>{allLabel}</SelectItem>
        {options.map((o) => (
          <SelectItem key={o.value} value={o.value}>
            {o.label}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  )
}

/** The filters of a list; `loading` = its rows are on the way, and every filter is disabled until they are in. */
export function FilterBar({ children, active, onClear, loading = false }: { children: ReactNode; active: boolean; onClear: () => void; loading?: boolean }) {
  const { t } = useI18n()
  return (
    <FiltersBusy.Provider value={loading}>
      <div className="flex flex-wrap items-center gap-2">
        {children}
        {active && (
          <Button variant="ghost" size="sm" disabled={loading} onClick={onClear}>
            <X /> {t('list.clearFilters')}
          </Button>
        )}
      </div>
    </FiltersBusy.Provider>
  )
}

/** Column header that sorts the list (on the backend); a second click flips the direction. */
export function SortHead({ field, label, state, className }: { field: string; label: ReactNode; state: { sort: string; dir: string; update: (c: Record<string, string | null>) => void; current: string; currentDir: string }; className?: string }) {
  const active = state.current === field
  const Icon = !active ? ChevronsUpDown : state.currentDir === 'asc' ? ArrowUp : ArrowDown
  return (
    <TableHead className={className}>
      <button
        type="button"
        className={cn('inline-flex items-center gap-1 hover:text-foreground', active && 'text-foreground')}
        onClick={() => state.update({ sort: field, dir: active ? (state.currentDir === 'asc' ? 'desc' : 'asc') : null })}
      >
        {label}
        <Icon className="size-3.5 opacity-60" />
      </button>
    </TableHead>
  )
}

/** `fixedSize`: no "per page" select (the picker dialogs always show the same number of items). */
export function Pager({
  page,
  pages,
  total,
  size,
  onPage,
  fixedSize,
}: {
  page: number
  pages: number
  total: number
  size: number
  onPage: (page: number, size?: number) => void
  fixedSize?: boolean
}) {
  const { t } = useI18n()
  const first = total ? (page - 1) * size + 1 : 0
  return (
    <div className="flex flex-wrap items-center justify-end gap-2 text-sm text-muted-foreground">
      <span className="tabular-nums">{t('list.range', { first, last: Math.min(page * size, total), total })}</span>
      {!fixedSize && (
        <Select value={String(size)} onValueChange={(v) => onPage(1, Number(v))}>
          <SelectTrigger size="sm" className="w-36">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {PAGE_SIZES.map((n) => (
              <SelectItem key={n} value={String(n)}>
                {t('list.perPage', { count: n })}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      )}
      <Button variant="ghost" size="icon" disabled={page <= 1} onClick={() => onPage(page - 1)} aria-label={t('list.previousPage')}>
        <ChevronLeft />
      </Button>
      <span className="tabular-nums">
        {page}/{pages}
      </span>
      <Button variant="ghost" size="icon" disabled={page >= pages} onClick={() => onPage(page + 1)} aria-label={t('list.nextPage')}>
        <ChevronRight />
      </Button>
    </div>
  )
}

export const LIST_PAGE = 'flex h-full min-h-[24rem] flex-col gap-4'

export function ListPageHeader({
  title,
  description,
  actions,
  children,
}: {
  title: string
  description: string
  actions: ReactNode
  children?: ReactNode
}) {
  return (
    <div className="flex flex-wrap items-center gap-2">
      <div className="min-w-0 grow basis-64 wrap-break-word">
        <h1 className="text-2xl font-semibold">{title}</h1>
        <p className="text-sm text-muted-foreground">{description}</p>
        {children}
      </div>
      <div className="ml-auto flex max-w-full flex-wrap items-center justify-end gap-3 empty:hidden">
        {actions}
      </div>
    </div>
  )
}

/** Table that fills the rest of the page and scrolls inside (the header sticks). */
/** Where a row goes whatever the sort (as the server's lists): the created ones (`is_new`), then the game's the
 * project edited (`edited`, "was original"), then the untouched ones. */
function rank(row: unknown): number {
  const r = row as { is_new?: boolean; edited?: boolean } | null
  return r?.is_new ? 0 : r?.edited ? 1 : 2
}

/** The sort of a list the page has whole (the server sorts the others): the state for SortHead and the rows sorted.
 * Created first, then edited, then the untouched (rank); inside each, unsorted rows keep their order; texts by name
 * (any case), empty values last. With `url` (useListState) the sort lives in the URL, as the server's lists. */
export function useLocalSort<T>(
  rows: T[],
  keys: Record<string, (row: T) => string | number | null | undefined>,
  url?: { sort: string; dir: string; update: (c: Record<string, string | number | null>) => void },
) {
  const [localSort, setSort] = useState('')
  const [localDir, setDir] = useState('')
  const sort = url ? (url.sort in keys ? url.sort : '') : localSort
  const dir = url ? url.dir : localDir
  const state = {
    sort,
    dir,
    update: (c: Record<string, string | null>) => {
      if (url) url.update(c)
      else {
        setSort(c.sort ?? '')
        setDir(c.dir ?? '')
      }
    },
    current: sort,
    currentDir: sort ? dir || 'asc' : '',
  }
  const key = keys[sort]
  const sign = state.currentDir === 'desc' ? -1 : 1
  const empty = (v: unknown) => v === null || v === undefined || v === ''
  const sorted = [...rows].sort((a, b) => {
    const group = rank(a) - rank(b)
    if (group || !key) return group
    const x = key(a)
    const y = key(b)
    if (empty(x) || empty(y)) return empty(x) ? (empty(y) ? 0 : 1) : -1
    const order = typeof x === 'number' && typeof y === 'number' ? x - y : String(x).localeCompare(String(y), undefined, { sensitivity: 'base', numeric: true })
    return order * sign
  })
  return { state, rows: sorted }
}

/** One page of a list the page has whole (useLocalSort's rows), for the same Pager as the server's lists: the page
 * and its size come from the URL (useListState). */
export function useLocalPage<T>(rows: T[], list: { page: number; size: number }) {
  const total = rows.length
  const pages = Math.max(1, Math.ceil(total / list.size))
  const page = Math.min(list.page, pages)
  return { rows: rows.slice((page - 1) * list.size, page * list.size), page, pages, total, size: list.size }
}

/** A list's table, scrolling under its fixed header. `loading` = its rows are on the way: a bar runs along the
 * bottom of the header; `empty` = there are no rows yet, and "Loading" shows below the header too. */
export function ScrollTable({ children, loading, empty }: { children: ReactNode; loading?: boolean; empty?: boolean }) {
  const { t } = useI18n()
  const table = useRef<HTMLTableElement>(null)
  // the header's height: the bar sits on its bottom border
  const [head, setHead] = useState(0)
  useEffect(() => {
    const thead = table.current?.tHead
    if (!thead) return
    const observer = new ResizeObserver(() => setHead(thead.offsetHeight))
    observer.observe(thead)
    return () => observer.disconnect()
  }, [])
  return (
    <div className="min-h-0 flex-1 overflow-auto rounded-md border">
      {loading && (
        <div className="pointer-events-none sticky top-0 left-0 z-20 h-0 w-full">
          <div className="absolute inset-x-0 h-0.5 overflow-hidden" style={{ top: Math.max(0, head - 2) }}>
            <div className="list-loading-bar h-full w-1/4 rounded-full bg-primary" />
          </div>
        </div>
      )}
      <table
        ref={table}
        aria-busy={loading || undefined}
        className={
          'w-full caption-bottom text-sm [&_td]:whitespace-nowrap [&_th]:whitespace-nowrap ' +
          '[&_thead]:sticky [&_thead]:top-0 [&_thead]:z-10 [&_thead]:bg-background [&_thead]:shadow-[inset_0_-1px_0_var(--border)] ' +
          '[&_[data-grow]]:w-full [&_[data-grow]]:whitespace-normal [&_td_img]:max-w-none'
        }
      >
        {children}
      </table>
      {loading && empty && <div className="py-10 text-center text-sm text-muted-foreground">{t('common.loading')}</div>}
    </div>
  )
}
