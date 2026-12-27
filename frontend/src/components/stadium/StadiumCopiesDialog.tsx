import { useMutation, useQuery } from '@tanstack/react-query'
import { Loader2 } from 'lucide-react'
import { useState } from 'react'
import { api } from '@/api/client'
import { Badge } from '@/components/common/detail'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { useI18n } from '@/i18n'
import { toast } from '@/lib/notify'
import { fileSize } from '@/lib/size'
import { useToken } from '@/state/queries'

/** The imported stadiums that are the game's own, untouched: the ticked ones give their teams back to the original and
 * leave the project. One the user edited since starts unticked. Compared when the window opens. */
export function StadiumCopiesDialog({ open, onOpenChange, onReplaced }: { open: boolean; onOpenChange: (o: boolean) => void; onReplaced: () => void }) {
  const { t, lang } = useI18n()
  const token = useToken()
  const { data, isFetching, isError } = useQuery({
    queryKey: ['stadium-copies', token],
    queryFn: api.stadiumCopies,
    enabled: open && !!token,
    staleTime: 0,
    gcTime: 0,
  })
  const items = isFetching ? [] : (data?.items ?? [])
  // only what the user clicked: the others follow the first choice
  const [clicked, setClicked] = useState<Record<number, boolean>>({})
  const on = (s: { id: number; changed: boolean }) => clicked[s.id] ?? !s.changed
  const picked = items.filter(on).map((s) => s.id)
  const close = (o: boolean) => {
    if (!o) setClicked({})
    onOpenChange(o)
  }
  const replace = useMutation({
    mutationFn: () => api.replaceStadiumCopies(picked),
    onSuccess: (out) => {
      if (out.replaced.length) toast.success(t('stadiumCopies.done', { count: out.replaced.length, teams: out.teams, backup: out.backup ?? '' }), { keep: true })
      else toast.info(t('stadiumCopies.nothing'))
      onReplaced()
      close(false)
    },
    onError: (e: Error) => toast.error(e.message),
  })
  return (
    <Dialog open={open} onOpenChange={(o) => !replace.isPending && close(o)}>
      <DialogContent width="lg">
        <DialogHeader>
          <DialogTitle>{t('stadiumCopies.title')}</DialogTitle>
          <DialogDescription>{t('stadiumCopies.description')}</DialogDescription>
        </DialogHeader>
        {isFetching ? (
          <p className="flex items-center gap-2 py-6 text-sm text-muted-foreground">
            <Loader2 className="size-4 animate-spin" /> {t('stadiumCopies.loading')}
          </p>
        ) : isError ? (
          <p className="py-6 text-sm text-destructive">{t('stadiumCopies.error')}</p>
        ) : items.length === 0 ? (
          <p className="py-6 text-sm text-muted-foreground">{t('stadiumCopies.empty')}</p>
        ) : (
          <>
            <label className="flex items-center gap-2 text-sm">
              <Checkbox
                checked={picked.length === items.length}
                disabled={replace.isPending}
                onCheckedChange={(v) => setClicked(Object.fromEntries(items.map((s) => [s.id, v === true])))}
              />
              {t('stadiumCopies.all')}
            </label>
            <div className="max-h-[50vh] overflow-y-auto rounded-md border">
              {items.map((s) => (
                <label key={s.id} className="flex min-h-9 items-center gap-2 border-b px-3 py-1 text-sm last:border-b-0 hover:bg-muted/50">
                  <Checkbox checked={on(s)} disabled={replace.isPending} onCheckedChange={(v) => setClicked((c) => ({ ...c, [s.id]: v === true }))} />
                  <span className="min-w-0 truncate font-medium">{s.name}</span>
                  <span className="shrink-0 text-xs text-muted-foreground tabular-nums">ID {s.id}</span>
                  {s.changed && <Badge tone="warn">{t('stadiumCopies.changed')}</Badge>}
                  <span className="ml-auto min-w-0 truncate text-xs text-muted-foreground">{t('stadiumCopies.becomes', { name: s.game_name, id: s.game_id })}</span>
                  <span className="w-20 shrink-0 text-right text-xs text-muted-foreground tabular-nums">{t('stadiumCopies.teams', { count: s.teams })}</span>
                  <span className="w-16 shrink-0 text-right text-xs text-muted-foreground tabular-nums">{fileSize(s.size, lang)}</span>
                </label>
              ))}
            </div>
            <p className="text-xs text-muted-foreground">{t('stadiumCopies.backupHint')}</p>
          </>
        )}
        <DialogFooter>
          <Button variant="outline" disabled={replace.isPending} onClick={() => close(false)}>
            {t('common.cancel')}
          </Button>
          <Button disabled={!picked.length || replace.isPending} onClick={() => replace.mutate()}>
            {replace.isPending && <Loader2 className="animate-spin" />}
            {replace.isPending ? t('stadiumCopies.replacing') : t('stadiumCopies.replace', { count: picked.length })}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
