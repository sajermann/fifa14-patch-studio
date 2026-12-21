import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Loader2, Save } from 'lucide-react'
import { useEffect, useState } from 'react'
import { api } from '@/api/client'
import type { TournamentList, TournamentSettings } from '@/api/types'
import { Field, NumberInput } from '@/components/common/form'
import { Choice } from '@/components/tournament/parts'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { useI18n, type MessageKey } from '@/i18n'
import { toast } from '@/lib/notify'

const MODES: TournamentSettings['originals'][] = ['auto', 'all', 'keep']

/** The choices for every tournament: the calendar's first year, what happens to the game's own ones, and the name of the
 * "country" the international ones are in. */
export function TournamentSettingsDialog({ open, onOpenChange, list }: { open: boolean; onOpenChange: (o: boolean) => void; list: Pick<TournamentList, 'settings' | 'min_year' | 'max_year'> | undefined }) {
  const { t } = useI18n()
  const qc = useQueryClient()
  const [form, setForm] = useState<{ year?: number; originals: TournamentSettings['originals']; name: string }>({ originals: 'auto', name: '' })
  const settings = list?.settings
  useEffect(() => {
    if (open && settings) setForm({ year: settings.year, originals: settings.originals, name: settings.international_name?.['*'] ?? '' })
  }, [open]) // eslint-disable-line react-hooks/exhaustive-deps
  const save = useMutation({
    mutationFn: () => api.saveTournamentSettings({ year: form.year ?? 0, originals: form.originals, international_name: { ...settings?.international_name, '*': form.name } }),
    onSuccess: () => {
      for (const k of ['tournaments', 'tournament', 'status']) void qc.invalidateQueries({ queryKey: [k] })
      toast.success(t('tournaments.settingsSaved'))
      onOpenChange(false)
    },
    onError: (e: Error) => toast.error(e.message),
  })
  const valid = !!list && form.year !== undefined && Number.isInteger(form.year) && form.year >= list.min_year && form.year <= list.max_year
  return (
    <Dialog open={open} onOpenChange={(o) => !save.isPending && onOpenChange(o)}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{t('tournaments.settings')}</DialogTitle>
          <DialogDescription>{t('tournaments.settingsHint')}</DialogDescription>
        </DialogHeader>
        <div className="space-y-4">
          <Field label={t('tournaments.year')} hint={t('tournaments.yearHint')}>
            <NumberInput value={form.year} min={list?.min_year} max={list?.max_year} onChange={(year) => setForm((f) => ({ ...f, year }))} />
          </Field>
          <Choice
            label={t('tournaments.originals')}
            hint={t(`tournaments.originals.${form.originals}Hint` as MessageKey)}
            value={form.originals}
            onChange={(v) => setForm((f) => ({ ...f, originals: v as TournamentSettings['originals'] }))}
            options={MODES.map((m) => ({ value: m, label: t(`tournaments.originals.${m}` as MessageKey) }))}
          />
          <Field label={t('tournaments.internationalName')} hint={t('tournaments.internationalNameHint')}>
            <Input value={form.name} maxLength={40} placeholder={t('tournaments.internationalNameDefault')} onChange={(e) => setForm((f) => ({ ...f, name: e.target.value }))} />
          </Field>
        </div>
        <DialogFooter>
          <Button variant="outline" disabled={save.isPending} onClick={() => onOpenChange(false)}>
            {t('common.cancel')}
          </Button>
          <Button disabled={!valid || save.isPending} onClick={() => save.mutate()}>
            {save.isPending ? <Loader2 className="animate-spin" /> : <Save />} {t('common.save')}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
