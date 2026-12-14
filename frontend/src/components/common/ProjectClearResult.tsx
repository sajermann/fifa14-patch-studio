import { FileX, Loader2, RotateCcw, Trash2 } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { useI18n, type MessageKey } from '@/i18n'
import { clock } from '@/lib/clock'

// the kinds of the project, in the sidebar's order, with the sidebar's names
const KINDS: [string, MessageKey][] = [
  ['country', 'nav.countries'],
  ['league', 'nav.leagues'],
  ['team', 'nav.teams'],
  ['player', 'nav.players'],
  ['stadium', 'nav.stadiums'],
  ['formation', 'nav.formations'],
  ['adboard', 'nav.adboards'],
  ['boot', 'nav.boots'],
  ['glove', 'nav.gloves'],
  ['ball', 'nav.balls'],
  ['eyes', 'nav.eyes'],
  ['hair', 'nav.hair'],
  ['beard', 'nav.beards'],
  ['numberfont', 'nav.numberfonts'],
  ['namefont', 'nav.namefonts'],
]

export type ProjectClearResult = { cleared: Record<string, number>; files: number; elapsed: number }

/** Clearing the whole project (the settings' danger zone), same layout as CacheClearProgressDialog: a spinner while
 * the request runs, then what left the project, kind by kind (created = deleted, edited = back to the game's). */
export function ProjectClearDialog({ open, result, onClose }: { open: boolean; result: ProjectClearResult | null; onClose: () => void }) {
  const { t } = useI18n()
  const done = !!result
  const rows = KINDS.map(([kind, label]) => ({
    kind,
    label,
    deleted: result?.cleared[`new_${kind}`] ?? 0,
    reset: result?.cleared[kind] ?? 0,
  })).filter((r) => r.deleted || r.reset)
  const total = rows.reduce((n, r) => n + r.deleted + r.reset, 0)

  return (
    <Dialog open={open}>
      <DialogContent width="md" showCloseButton={false} onEscapeKeyDown={(e) => e.preventDefault()} onInteractOutside={(e) => e.preventDefault()}>
        <DialogHeader>
          <DialogTitle>{done ? t('danger.doneTitle') : t('danger.progressTitle')}</DialogTitle>
          <DialogDescription>{done ? t('danger.doneDescription') : t('danger.progressDescription')}</DialogDescription>
        </DialogHeader>
        {done && (
          <table className="w-full text-sm">
            <thead className="text-xs text-muted-foreground">
              <tr>
                <th className="pb-1 text-left font-normal" />
                <th className="pb-1 text-right font-normal">
                  <span className="inline-flex items-center gap-1">
                    <Trash2 className="size-3.5" /> {t('danger.deleted')}
                  </span>
                </th>
                <th className="pb-1 text-right font-normal">
                  <span className="inline-flex items-center gap-1">
                    <RotateCcw className="size-3.5" /> {t('danger.reset')}
                  </span>
                </th>
              </tr>
            </thead>
            <tbody className="tabular-nums">
              {rows.map((r) => (
                <tr key={r.kind} className="border-t">
                  <td className="py-1.5">{t(r.label)}</td>
                  <td className="py-1.5 text-right">{r.deleted || '—'}</td>
                  <td className="py-1.5 text-right">{r.reset || '—'}</td>
                </tr>
              ))}
              <tr className="border-t">
                <td className="py-1.5">
                  <span className="inline-flex items-center gap-2">
                    <FileX className="size-4" /> {t('danger.files')}
                  </span>
                </td>
                <td className="py-1.5 text-right">{result.files || '—'}</td>
                <td />
              </tr>
            </tbody>
          </table>
        )}
        <div className="flex items-center gap-3 border-t pt-3">
          <p className="flex flex-1 items-center gap-1.5 text-xs text-muted-foreground">
            {done ? (
              t('danger.done', { count: total, time: clock(result.elapsed) })
            ) : (
              <>
                <Loader2 className="size-3 animate-spin" /> {t('danger.starting')}
              </>
            )}
          </p>
          <Button variant="outline" size="sm" onClick={onClose} disabled={!done}>
            {t('common.close')}
          </Button>
        </div>
      </DialogContent>
    </Dialog>
  )
}
