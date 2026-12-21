import { useState } from 'react'
import type { ListParams } from '@/api/client'
import type { PickPage } from '@/api/types'
import type { PickerPage } from '@/components/common/PickerDialog'
import { useList } from '@/state/queries'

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
}: {
  /** the first part of the query key (the list's: saving an item there refreshes the picker too) */
  kind: string
  fetcher: (p: ListParams) => Promise<PickPage<T>>
  params?: ListParams
  open: boolean
}) {
  const [q, setQ] = useState('')
  const [page, setPage] = useState(1)
  const { data, isFetching } = useList(kind, { ...params, q: q.trim() || undefined, page, size: PICKER_PAGE_SIZE }, fetcher, { enabled: open, scope: 'picker' })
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
