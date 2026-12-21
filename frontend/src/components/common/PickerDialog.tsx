import { LoaderCircle } from 'lucide-react'
import { type ReactNode, useState } from 'react'
import { cn } from '@/lib/utils'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { useI18n } from '@/i18n'
import { Pager, SearchInput } from '@/lib/list'

/** One page of the list, cut by the backend (search, order and page come from the API): the dialog shows the
 * groups as they come and the arrows ask the caller for another page (no "per page" choice). */
export interface PickerPage {
  page: number
  pages: number
  total: number
  size: number
  onPage: (page: number) => void
}

export interface PickerItem<K> {
  key: K
  icon: ReactNode
  title: ReactNode
  subtitle?: ReactNode
  disabled?: boolean
}

export interface PickerGroup<K> {
  label?: string
  items: PickerItem<K>[]
}

/** The app's "add" dialog (the same as the Street Studio's): a search box and a list (optionally in groups) of items
 * with an image, a title, a line below it and an Add button. A list from the database comes a page at a time from
 * the backend (`paged`, lib/pickerList.ts); the others are filtered by the caller with `query`; it stays open, so several
 * items can be added in a row (onPick may be async: its button spins meanwhile). */
export function PickerDialog<K extends string | number>({
  open,
  onOpenChange,
  title,
  description,
  placeholder,
  query,
  onQuery,
  groups,
  header,
  notice,
  empty,
  disabled,
  loading,
  actionLabel,
  onPick,
  paged,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
  title: string
  description: string
  placeholder: string
  query: string
  onQuery: (q: string) => void
  groups: PickerGroup<K>[]
  header?: ReactNode // above the search box (e.g. a choice that applies to what is added)
  notice?: ReactNode // a line above the list (e.g. why nothing can be added)
  empty: string
  disabled?: boolean // every Add button (e.g. the target is full)
  loading?: boolean // the items (of this search) are still on the way
  actionLabel?: string // text of the item buttons (default: Add)
  onPick: (key: K) => unknown
  paged?: PickerPage // a page from the backend, with the arrows below the list
}) {
  const { t } = useI18n()
  const [busy, setBusy] = useState<K>()
  const pick = async (key: K) => {
    setBusy(key)
    try {
      await onPick(key)
    } finally {
      setBusy(undefined)
    }
  }
  const shown = groups.filter((g) => g.items.length > 0)
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      {/* one size for every picker, whatever it lists, its texts and while it loads: the list takes what is left */}
      <DialogContent width="lg" className="flex h-[min(41rem,calc(100svh-2rem))] flex-col">
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
          <DialogDescription>{description}</DialogDescription>
        </DialogHeader>
        {header}
        <SearchInput value={query} onChange={onQuery} placeholder={placeholder} className="w-full" />
        {notice && <p className="text-sm text-muted-foreground">{notice}</p>}
        {/* the rest of the dialog's height: searching does not shrink it (no flicker); many results scroll */}
        <div
          key={paged?.page} // a new page starts at its top
          className={cn('min-h-0 flex-1 overflow-y-auto pr-3', loading && shown.length > 0 && 'opacity-60')}
          aria-busy={loading}
        >
          {loading && shown.length === 0 ? (
            <div className="flex h-full items-center justify-center gap-2 text-sm text-muted-foreground">
              <LoaderCircle className="size-4 animate-spin" /> {t(query.trim() ? 'common.searching' : 'common.loading')}
            </div>
          ) : shown.length === 0 ? (
            <p className="py-2 text-sm text-muted-foreground">{empty}</p>
          ) : (
            shown.map((g, k) => (
              <div key={k}>
                {g.label && <p className="sticky top-0 z-10 bg-background px-2 py-1.5 text-xs font-medium text-muted-foreground">{g.label}</p>}
                <ul className="divide-y">
                  {g.items.map((item) => (
                    <li key={String(item.key)} className="flex items-center justify-between gap-2 py-2">
                      <span className="flex min-w-0 items-center gap-2">
                        {/* a box that never shrinks: a long title does not squeeze the image (rows stay aligned) */}
                        <span className="flex h-9 min-w-9 shrink-0 items-center justify-center">{item.icon}</span>
                        <span className="min-w-0">
                          <span className="block truncate">{item.title}</span>
                          {item.subtitle && <span className="block truncate text-xs text-muted-foreground">{item.subtitle}</span>}
                        </span>
                      </span>
                      <Button size="sm" variant="outline" disabled={disabled || item.disabled || busy !== undefined} onClick={() => void pick(item.key)}>
                        {busy === item.key && <LoaderCircle className="animate-spin" />}
                        {actionLabel ?? t('common.add')}
                      </Button>
                    </li>
                  ))}
                </ul>
              </div>
            ))
          )}
        </div>
        {/* the arrows' row is always there (empty with nothing to page): every picker keeps the same height */}
        <div className="min-h-8">
          {paged && paged.total > 0 && <Pager page={paged.page} pages={paged.pages} total={paged.total} size={paged.size} fixedSize onPage={paged.onPage} />}
        </div>
      </DialogContent>
    </Dialog>
  )
}
