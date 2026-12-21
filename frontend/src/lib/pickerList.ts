import { useState } from 'react'
import type { ListParams } from '@/api/client'
import type { PickPage } from '@/api/types'
import type { PickerPage } from '@/components/common/PickerDialog'
import { useList } from '@/state/queries'

/** The rows the picker dialogs brought in this session, by list and key: what a page shows of an item picked there and
 * not saved yet (the page only keeps its id; once saved, the page's own data has it). */
const seen = new Map<string, object>()

const keyOf = (r: object) => ('code' in r ? r.code : 'trophy' in r && !('id' in r) ? r.trophy : (r as { id: unknown }).id) as number

/** Keeps rows a page got some other way and is about to use before saving (a whole league's teams). */
export function rememberRows(list: string, rows: object[]) {
  for (const r of rows) seen.set(`${list}:${keyOf(r)}`, r)
}

/** The row of an item picked in a dialog of `list` (its `kind`; equipment: `equipment-<kind>`). */
export const pickedRow = <T extends object>(list: string, key: number | null | undefined) => (key == null ? undefined : (seen.get(`${list}:${key}`) as T | undefined))

const isNew = (r: object) => 'is_new' in r && !!r.is_new

/** Items per page of the picker dialogs (fixed: no "per page" choice). */
export const PICKER_PAGE_SIZE = 50

/** The list of a picker dialog: one request per page, with the search, the order (the user's created items first) and
 * the page made by the backend; nothing is asked while the dialog is closed. The page is cut in the dialog's two
 * groups (created / the game's) as it comes. Items already chosen stay in their place (the caller disables them), so
 * the pages and the count stay right. */
export function usePickerList<T extends object>({
  kind,
  fetcher,
  params = {},
  open,
  remember = kind,
}: {
  /** the first part of the query key (the list's: saving an item there refreshes the picker too) */
  kind: string
  fetcher: (p: ListParams) => Promise<PickPage<T>>
  params?: ListParams
  open: boolean
  /** the list its rows are remembered under (pickedRow), when it is not the kind */
  remember?: string
}) {
  const [q, setQ] = useState('')
  const [page, setPage] = useState(1)
  const rows = async (p: ListParams) => {
    const found = await fetcher(p)
    rememberRows(remember, found.items)
    return found
  }
  const { data, isFetching } = useList(kind, { ...params, q: q.trim() || undefined, page, size: PICKER_PAGE_SIZE }, rows, { enabled: open, scope: 'picker' })
  const items = data?.items ?? []
  const paged: PickerPage = { page: data?.page ?? page, pages: data?.pages ?? 1, total: data?.total ?? 0, size: data?.size ?? PICKER_PAGE_SIZE, onPage: setPage }
  return {
    query: q,
    /** a new search starts at page 1 */
    onQuery: (v: string) => {
      setQ(v)
      setPage(1)
    },
    /** back to the first page with no search (the dialog closed) */
    reset: () => {
      setQ('')
      setPage(1)
    },
    items,
    /** a list with created items: the user's (they come first) and the game's */
    created: items.filter(isNew),
    game: items.filter((r) => !isNew(r)),
    loading: !data || isFetching,
    paged,
  }
}
