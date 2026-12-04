import { CalendarSync, Plus, Trash2 } from 'lucide-react'
import type { TournamentCalendar as Calendar, TournamentPreview, TournamentRules } from '@/api/types'
import { FillScroll, Section } from '@/components/common/detail'
import { Field } from '@/components/common/form'
import { Choice, Toggle } from '@/components/tournament/parts'
import { addDays, DAY_MODELS, WEEKDAYS, modelOf, modelsFor, phaseNames, tidy, useDayText, useWeekday } from '@/components/tournament/rules'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { useI18n, type MessageKey } from '@/i18n'

const NONE = 'none'
const CUSTOM = 'custom'

/** The select of the day models (the New dialog and the Calendar tab); 'custom' only where the days can be chosen. */
export function DayModelChoice({ rules, value, onChange, custom }: { rules: TournamentRules; value: string; onChange: (id: string) => void; custom?: boolean }) {
  const { t } = useI18n()
  const ids = [...modelsFor(rules.format).map((m) => m.id), ...(custom ? [CUSTOM] : [])]
  return <Choice label={t('tournament.model')} value={value} onChange={onChange} options={ids.map((id) => ({ value: id, label: t(`tournament.model.${id}` as MessageKey) }))} />
}

/** When a tournament is played: the first and last day, the days of the week, the breaks, and the date of each round. */
export function TournamentCalendar({ rules, year, preview, onChange }: { rules: TournamentRules; year: number; preview: TournamentPreview | undefined; onChange: (c: Calendar) => void }) {
  const { t } = useI18n()
  const weekday = useWeekday()
  const dayText = useDayText()
  const calendar = rules.calendar ?? {}
  const set = (change: Partial<Calendar>) => onChange(tidy({ ...calendar, ...change }))
  const phases = preview?.phases ?? []
  const names = phaseNames(t, phases)
  const rounds = phases.flatMap((p, i) => p.dates.map((date, r) => ({ name: names[i], number: r + 1, of: p.dates.length, date })))
  const dates = calendar.dates
  const pauses = calendar.pauses ?? []
  const model = modelOf(calendar)
  const days = WEEKDAYS.map((d) => ({ value: String(d), label: weekday(d) }))
  const setDate = (i: number, date: string) => date && set({ dates: dates?.map((x, k) => (k === i ? date : x)) })
  const pickModel = (id: string) => {
    const picked = DAY_MODELS.find((m) => m.id === id)
    // "custom" starts from days no model has
    set(picked ? { main: picked.main, mid: picked.mid, spread: !!picked.spread } : { main: calendar.main ?? 0, mid: 4, spread: false })
  }
  // a week without matches: the second one of the tournament, or the one after the last pause
  const addPause = () => {
    const from = pauses.length ? addDays(pauses[pauses.length - 1][1], 1) : addDays(calendar.first ?? '', 7)
    set({ pauses: [...pauses, [from, addDays(from, 6)]] })
  }
  const setPause = (i: number, at: 0 | 1, v: string) => {
    if (v) set({ pauses: pauses.map(([a, b], k) => (k !== i ? [a, b] : at ? [a, v] : [v, b < v ? v : b])) })
  }
  return (
    <div className="space-y-4">
      {!dates && (
        <>
          <Section title={t('tournament.when')} description={t('tournament.whenHint', { year, next: year + 1 })}>
            <div className="space-y-4">
              <div className="grid gap-4 sm:grid-cols-2">
                <Field label={t('tournament.first')}>
                  <Input type="date" min={`${year}-01-01`} max={`${year + 1}-06-30`} value={calendar.first ?? ''} onChange={(e) => set({ first: e.target.value || undefined })} />
                </Field>
                <Field label={t('tournament.last')} hint={t('tournament.lastHint')}>
                  <Input type="date" min={calendar.first} max={`${year + 1}-06-30`} value={calendar.last ?? ''} onChange={(e) => set({ last: e.target.value || undefined })} />
                </Field>
              </div>
              <DayModelChoice rules={rules} custom value={model} onChange={pickModel} />
              {model === CUSTOM && (
                <div className="grid gap-4 sm:grid-cols-2">
                  <Choice label={t('tournament.mainDay')} value={String(calendar.main ?? 0)} options={days} onChange={(v) => set({ main: Number(v) })} />
                  <Choice
                    label={t('tournament.midDay')}
                    value={calendar.mid === undefined ? NONE : String(calendar.mid)}
                    options={[{ value: NONE, label: t('field.none') }, ...days]}
                    onChange={(v) => set({ mid: v === NONE ? undefined : Number(v) })}
                  />
                </div>
              )}
              {model === CUSTOM && rules.format === 'league' && <Toggle label={t('tournament.spread')} hint={t('tournament.spreadHint')} checked={!!calendar.spread} onChange={(v) => set({ spread: v })} />}
            </div>
          </Section>
          <Section
            title={t('tournament.pauses')}
            description={t('tournament.pausesHint')}
            action={
              <Button size="sm" variant="outline" disabled={!calendar.first} onClick={addPause}>
                <Plus /> {t('tournament.addPause')}
              </Button>
            }
          >
            {pauses.length === 0 && <p className="text-sm text-muted-foreground">{t('tournament.noPauses')}</p>}
            <div className="space-y-2">
              {pauses.map(([a, b], i) => (
                <div key={i} className="flex flex-wrap items-center gap-2 text-sm">
                  {t('tournament.pauseFrom')}
                  <Input type="date" className="w-40" value={a} onChange={(e) => setPause(i, 0, e.target.value)} aria-label={t('tournament.pauseFrom')} />
                  {t('tournament.pauseTo')}
                  <Input type="date" className="w-40" min={a} value={b} onChange={(e) => setPause(i, 1, e.target.value)} aria-label={t('tournament.pauseTo')} />
                  <Button variant="ghost" size="sm" onClick={() => set({ pauses: pauses.filter((_, k) => k !== i) })}>
                    <Trash2 /> {t('common.remove')}
                  </Button>
                </div>
              ))}
            </div>
          </Section>
        </>
      )}
      <Section
        title={t('tournament.dates')}
        description={t(dates ? 'tournament.datesByHandHint' : 'tournament.datesHint')}
        action={
          dates && (
            <Button size="sm" variant="outline" onClick={() => set({ dates: undefined })}>
              <CalendarSync /> {t('tournament.datesAgain')}
            </Button>
          )
        }
      >
        <div className="space-y-3">
          {!dates && rounds.length > 0 && <Toggle label={t('tournament.datesByHand')} checked={false} onChange={() => set({ dates: rounds.map((r) => r.date) })} />}
          {(dates || rounds.length > 0) && (
            <FillScroll>
              <Table>
                <TableHeader className="sticky top-0 z-10 shadow-[0_1px_0_var(--border)] [&_th]:bg-card">
                  <TableRow>
                    <TableHead className="w-12 text-center">#</TableHead>
                    <TableHead>{t('tournament.colPhase')}</TableHead>
                    <TableHead className="w-56">{t('tournament.colDate')}</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {(dates ?? rounds.map((r) => r.date)).map((date, i) => {
                    const r = rounds[i] // none while the dates chosen by hand have something wrong
                    return (
                      <TableRow key={i}>
                        <TableCell className="text-center text-muted-foreground tabular-nums">{i + 1}</TableCell>
                        <TableCell>
                          {r?.name ?? '—'}
                          {r && r.of > 1 && <span className="text-muted-foreground"> · {t('tournament.gameNumber', { number: r.number })}</span>}
                        </TableCell>
                        <TableCell className="tabular-nums">
                          {dates ? <Input type="date" className="h-8 w-40" value={date} onChange={(e) => setDate(i, e.target.value)} aria-label={`${t('tournament.colDate')} ${i + 1}`} /> : dayText(date)}
                        </TableCell>
                      </TableRow>
                    )
                  })}
                </TableBody>
              </Table>
            </FillScroll>
          )}
        </div>
      </Section>
    </div>
  )
}
