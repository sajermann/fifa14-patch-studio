import { useQueryClient } from '@tanstack/react-query'
import { Loader2, Trash2 } from 'lucide-react'
import { useRef, useState } from 'react'
import { ApiError, api } from '@/api/client'
import type { BulkKind } from '@/api/types'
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
import { Checkbox } from '@/components/ui/checkbox'
import { BulkDeleteProgressDialog } from '@/components/common/BulkDeleteProgress'
import { useI18n, type MessageKey } from '@/i18n'
import { toast } from '@/lib/notify'

// ---------------------------------------------------------------- selection in the lists (as in the Street Studio)
/** Rows picked by their checkbox; the header one asks "this page or every page". ownCount: how many can be picked on
 * every page; fetchOwn: the same list asked for their ids, only when the user picks every page. */
export function useListSelection(pageKeys: number[], ownCount: number | undefined, fetchOwn: () => Promise<{ own_ids?: number[] }>) {
  const { t } = useI18n()
  const [selected, setSelected] = useState<Set<number>>(new Set())
  const [askAll, setAskAllOpen] = useState(false)
  const [loadingAll, setLoadingAll] = useState(false)
  const asked = useRef(0) // closing the window drops the answer still on its way
  const setAskAll = (open: boolean) => {
    asked.current += 1
    setLoadingAll(false)
    setAskAllOpen(open)
  }
  const toggle = (key: number) =>
    setSelected((s) => {
      const next = new Set(s)
      if (next.has(key)) next.delete(key)
      else next.add(key)
      return next
    })
  const pick = (keys: number[]) => {
    setSelected((s) => new Set([...s, ...keys]))
    setAskAll(false)
  }
  const pickAll = async () => {
    const mine = ++asked.current
    setLoadingAll(true)
    try {
      const { own_ids } = await fetchOwn()
      if (mine === asked.current) pick(own_ids ?? [])
    } catch (e) {
      if (mine !== asked.current) return
      setLoadingAll(false)
      toast.error(e instanceof ApiError ? e.message : t('share.selectAllError'))
    }
  }
  const allOnPage = pageKeys.length > 0 && pageKeys.every((k) => selected.has(k))
  return { selected, toggle, clear: () => setSelected(new Set()), allOnPage, askAll, setAskAll, pick, pickAll, loadingAll, pageKeys, ownCount: ownCount ?? 0 }
}
export type ListSelection = ReturnType<typeof useListSelection>

export function SelectAllCheckbox({ selection }: { selection: ListSelection }) {
  const { t } = useI18n()
  return (
    <Checkbox
      checked={selection.allOnPage}
      disabled={!selection.pageKeys.length}
      aria-label={t('share.selectAll')}
      onCheckedChange={(v) => {
        if (v === true) selection.setAskAll(true)
        else selection.clear()
      }}
    />
  )
}

export function RowCheckbox({ selection, value }: { selection: ListSelection; value: number }) {
  const { t } = useI18n()
  return (
    <span onClick={(e) => e.stopPropagation()}>
      <Checkbox checked={selection.selected.has(value)} onCheckedChange={() => selection.toggle(value)} aria-label={t('share.select')} />
    </span>
  )
}

export function SelectAllDialog({ selection }: { selection: ListSelection }) {
  const { t } = useI18n()
  return (
    <AlertDialog open={selection.askAll} onOpenChange={selection.setAskAll}>
      {/* three buttons with counts: the medium width (ui/dialog-width.ts) */}
      <AlertDialogContent width="md">
        <AlertDialogHeader>
          <AlertDialogTitle>{t('share.selectAllTitle')}</AlertDialogTitle>
          <AlertDialogDescription>
            {t('share.selectAllDescription', { page: selection.pageKeys.length, all: selection.ownCount })}
          </AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel>{t('common.cancel')}</AlertDialogCancel>
          <Button variant="outline" disabled={selection.loadingAll} onClick={() => selection.pick(selection.pageKeys)}>
            {t('share.selectPage', { count: selection.pageKeys.length })}
          </Button>
          {/* a plain button: the window stays open, loading, until the ids are in */}
          <Button disabled={selection.loadingAll} aria-busy={selection.loadingAll} onClick={() => void selection.pickAll()}>
            {selection.loadingAll && <Loader2 className="animate-spin" />}
            {t('share.selectEvery', { count: selection.ownCount })}
          </Button>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  )
}

/** "Delete (n)" of the selected rows, with the confirmation. A created item leaves the project, an edited one of the
 * game goes back to the game's; `invalidate` = the queries that show them. */
export function BulkActions({ kind, selection, invalidate, split }: {
  kind: BulkKind
  selection: ListSelection
  invalidate: string[]
  /** a list of more than one kind: the ids of each one among the picked keys */
  split?: (keys: number[]) => [BulkKind, number[]][]
}) {
  const { t } = useI18n()
  const qc = useQueryClient()
  const picked = [...selection.selected]
  // the entries picked when the confirmation opened (the count stays while it closes)
  const [deleting, setDeleting] = useState<number[] | null>(null)
  // the entries being deleted (the progress window shows while it runs)
  const [busy, setBusy] = useState<number[] | null>(null)
  const run = async (ids: number[]) => {
    setBusy(ids)
    try {
      let done = 0
      let skipped = 0
      let cancelled = false
      const groups: [BulkKind, number[]][] = split ? split(ids) : [[kind, ids]]
      for (const [each, its] of groups) {
        if (!its.length || cancelled) continue
        const out = await api.bulkDelete(each, its)
        done += out.deleted.length + out.reset.length
        skipped += out.skipped.length
        cancelled = !!out.cancelled
      }
      if (cancelled) toast.info(t('bulkDelete.stopped', { count: done }), { keep: true })
      else if (done) toast.success(t('share.deleted', { count: done }), { keep: true })
      if (skipped) toast.warning(t(`share.deleteSkipped.${kind}` as MessageKey, { count: skipped }), { keep: true })
      selection.clear()
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message : t('share.deleteError'))
    } finally {
      for (const k of [...invalidate, 'status', 'options']) void qc.invalidateQueries({ queryKey: [k] })
      setBusy(null)
    }
  }
  return (
    <div className="ml-auto flex gap-2">
      <Button variant="outline" size="sm" disabled={!picked.length || !!busy} onClick={() => setDeleting(picked)}>
        <Trash2 /> {t('share.deleteSelected', { count: picked.length })}
      </Button>
      <AlertDialog open={!!deleting} onOpenChange={(open) => !open && setDeleting(null)}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>{t('share.deleteTitle', { count: deleting?.length ?? 0 })}</AlertDialogTitle>
            <AlertDialogDescription>{t(`share.deleteDescription.${kind}` as MessageKey)}</AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>{t('common.cancel')}</AlertDialogCancel>
            <AlertDialogAction onClick={() => deleting && void run(deleting)}>{t('common.delete')}</AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
      <BulkDeleteProgressDialog open={!!busy} total={busy?.length ?? 0} />
    </div>
  )
}
