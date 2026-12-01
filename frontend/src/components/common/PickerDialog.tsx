import { LoaderCircle } from 'lucide-react'
import { type ReactNode, useState } from 'react'
import { cn } from '@/lib/utils'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { useI18n } from '@/i18n'
import { SearchInput } from '@/lib/list'

/** Items shown in each group: a few at first, more for a search (the rest only comes by searching). */
const FIRST = 10
const FOUND = 50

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
 * with an image, a title, a line below it and an Add button. The caller filters by `query`; it stays open, so several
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
  everyItem,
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
  everyItem?: boolean // no limit per group (groups that are not new / original items)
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
  const limit = everyItem ? undefined : query.trim() ? FOUND : FIRST
  const shown = groups.filter((g) => g.items.length > 0).map((g) => ({ ...g, items: g.items.slice(0, limit) }))
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent width="md">
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
          <DialogDescription>{description}</DialogDescription>
        </DialogHeader>
        {header}
        <SearchInput value={query} onChange={onQuery} placeholder={placeholder} loading={loading} className="w-full" />
        {notice && <p className="text-sm text-muted-foreground">{notice}</p>}
        {/* fixed height: searching does not shrink the dialog (no flicker); many results scroll */}
        <div className={cn('h-96 overflow-y-auto pr-3', loading && shown.length > 0 && 'opacity-60')} aria-busy={loading}>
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
      </DialogContent>
    </Dialog>
  )
}
