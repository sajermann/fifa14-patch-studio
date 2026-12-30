import { useQuery } from '@tanstack/react-query'
import { Loader2, Pencil, Undo2, Wand2 } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Slider } from '@/components/ui/slider'
import { api } from '@/api/client'
import type { FieldValue, StadiumDetail } from '@/api/types'
import { Section } from '@/components/common/detail'
import { Stadium3D } from '@/components/common/stadium'
import { LoadingBlock } from '@/components/layout/LoadingBlock'
import { useI18n } from '@/i18n'
import { toast } from '@/lib/notify'
import { cn } from '@/lib/utils'
import { useToken } from '@/state/queries'
import {
  areaOf,
  areasMirrored,
  BENCH_SEATS,
  benchesMirrored,
  benchOf,
  changeAreas,
  changeBenches,
  HALF_LENGTH,
  SidelineDrawing,
  STRIP,
  TEAMS,
  TECHNICAL_AREAS,
  type Area,
  type Bench,
} from './sidelineDrawing'

const MIN_STEPS = 5 // an area is at least 0.5 m each way (the slider's step is 0.1)
const BENCH_HALF = 30 // m to each side of the middle: the benches are near it, and the substitutes close to each other
const HAND_BENCHES = [-800, -670, -540, -4000, 0, 540, 670, 800, -4000, 0] // where the sliders start when set by hand

/** The tab of the coaches and the substitutes: where they stand and sit, seen from above, and the sliders of each. Both
 * are optional: what the stadium came with stays as it is until the user changes it or asks for the automatic places. */
export function StadiumSideline({ stadium, fields, setField }: { stadium: StadiumDetail; fields: Record<string, FieldValue>; setField: (name: string, v: FieldValue) => void }) {
  const { t } = useI18n()
  const token = useToken()
  const [focus, setFocus] = useState(0) // changed = the 3D's camera goes to the bench again
  const { data, error } = useQuery({
    queryKey: ['stadium-sideline', token, stadium.id, stadium.updated_at],
    queryFn: () => api.stadiumSideline(stadium.id),
    enabled: !!token,
  })
  if (error) return <p className="text-sm text-destructive">{(error as Error).message}</p>
  if (!data) return <LoadingBlock />
  const numbers = (name: string) => (Array.isArray(fields[name]) ? (fields[name] as number[]) : null)
  const areas = { own: numbers(TECHNICAL_AREAS), came: data.technical_areas }
  const benches = { own: numbers(BENCH_SEATS), came: data.bench_seats }
  const shownAreas = areas.own ?? areas.came
  const shownBenches = benches.own ?? benches.came
  return (
    <div className="grid items-start gap-4 xl:grid-cols-2">
      <Stadium3D
        stadium={stadium}
        open
        sideline={{ areas: shownAreas, benches: shownBenches }}
        focus={focus}
        className={cn('xl:sticky xl:top-0 xl:order-last', stadium.times.length > 0 && 'h-[30rem] xl:h-[min(44rem,calc(100vh-18rem))]')}
      />
      <div className="grid gap-4">
        <Section title={t('sideline.above')} description={t('sideline.aboveHint')}>
          <SidelineDrawing areas={shownAreas} benches={shownBenches} />
        </Section>
        <Places
          stadium={stadium}
          field={TECHNICAL_AREAS}
          title={t('technicalAreas.title')}
          hint={t('technicalAreas.hint')}
          own={areas.own}
          came={areas.came}
          from={data.source && t(`technicalAreas.source.${data.source}`, { name: data.stadium_name ?? `#${data.stadium ?? ''}` })}
          start={data.game_areas}
          isMirrored={areasMirrored}
          onChange={(v) => {
            setField(TECHNICAL_AREAS, v)
            setFocus((n) => n + 1)
          }}
        >
          {(value, team, mirror) => <AreaSliders area={areaOf(value, team)} onChange={(change) => setField(TECHNICAL_AREAS, changeAreas(value, team, change, mirror()))} />}
        </Places>
        <Places
          stadium={stadium}
          field={BENCH_SEATS}
          title={t('benchSeats.title')}
          hint={t('benchSeats.hint')}
          own={benches.own}
          came={benches.came}
          from={t('benchSeats.source')}
          start={HAND_BENCHES}
          isMirrored={benchesMirrored}
          onChange={(v) => {
            setField(BENCH_SEATS, v)
            setFocus((n) => n + 1)
          }}
        >
          {(value, team, mirror) => <BenchSliders bench={benchOf(value, team * 5)} onChange={(change) => setField(BENCH_SEATS, changeBenches(value, team, change, mirror()))} />}
        </Places>
      </div>
    </div>
  )
}

/** One of the two fields: its buttons, where the shown value is from and the sliders of each team. */
function Places({
  stadium,
  field,
  title,
  hint,
  own,
  came,
  from,
  start,
  isMirrored,
  onChange,
  children,
}: {
  stadium: StadiumDetail
  field: typeof TECHNICAL_AREAS | typeof BENCH_SEATS
  title: string
  hint: string
  own: number[] | null
  came: number[] | null
  from: string | null
  start: number[]
  isMirrored: (value: number[]) => boolean
  onChange: (v: number[] | null) => void
  /** `mirror`, called when a slider moves = whether the other team follows it */
  children: (value: number[], team: number, mirror: () => boolean) => ReactNode
}) {
  const { t } = useI18n()
  const [finding, setFinding] = useState(false)
  const [chosen, setChosen] = useState<boolean | null>(null) // null = as the teams are: on when one is the mirror of the other
  const shown = own ?? came
  const mirrored = chosen ?? (!!shown && isMirrored(shown))
  const mirror = () => {
    setChosen(mirrored) // moving a slider never turns it on or off
    return mirrored
  }
  const automatic = async () => {
    setFinding(true)
    try {
      const { value, source } = await api.automaticSideline(stadium.id, field)
      if (!value) toast.error(t('benchSeats.notFound'))
      else if (came && value.every((v, i) => v === came[i])) {
        onChange(null)
        toast.success(t('sideline.alreadyRight'))
      } else {
        onChange(value)
        if (source === 'paint' || source === 'default') toast[source === 'paint' ? 'success' : 'info'](t(`technicalAreas.found.${source}`))
      }
    } catch (e) {
      toast.error((e as Error).message)
    } finally {
      setFinding(false)
    }
  }
  return (
    <Section
      title={title}
      description={hint}
      action={
        <div className="flex flex-wrap justify-end gap-2">
          {own && (
            <Button variant="outline" size="sm" onClick={() => onChange(null)}>
              <Undo2 /> {t(came ? 'sideline.asItCame' : 'sideline.clear')}
            </Button>
          )}
          {!shown && (
            <Button variant="outline" size="sm" onClick={() => onChange(start)}>
              <Pencil /> {t('sideline.byHand')}
            </Button>
          )}
          <Button variant="outline" size="sm" disabled={finding} onClick={() => void automatic()}>
            {finding ? <Loader2 className="animate-spin" /> : <Wand2 />} {t('sideline.automatic')}
          </Button>
        </div>
      }
    >
      <div className="grid gap-5">
        <p className={cn('text-sm', own ? 'font-medium text-primary' : 'text-muted-foreground')}>{own ? t('sideline.own') : shown ? from : t('sideline.none')}</p>
        {shown && (
          <label className="flex items-start gap-2 text-sm">
            <Checkbox className="mt-0.5" checked={mirrored} onCheckedChange={(v) => setChosen(v === true)} />
            <span>
              {t('sideline.mirror')}
              <span className="block text-muted-foreground">{t('sideline.mirrorHint')}</span>
            </span>
          </label>
        )}
        {shown &&
          TEAMS.map(({ key, fill }, team) => (
            <div key={key} className="grid content-start gap-3">
              <p className="flex items-center gap-2 text-sm font-medium">
                <svg className="size-3" viewBox="0 0 10 10" aria-hidden>
                  <rect width="10" height="10" rx="2" className={fill} />
                </svg>
                {t(`sideline.${key}`)}
              </p>
              {children(shown, team, mirror)}
            </div>
          ))}
      </div>
    </Section>
  )
}

/** Numbers in meters as the language writes them, and a place along the sideline. */
function useMeters(digits: number) {
  const { t, lang } = useI18n()
  const meters = (v: number) => `${v.toLocaleString(lang, { minimumFractionDigits: digits, maximumFractionDigits: digits })} m`
  const place = (v: number) => (v === 0 ? meters(0) : `${meters(Math.abs(v))} ${t(v < 0 ? 'sideline.left' : 'sideline.right')}`)
  return { meters, place }
}

function Row({ label, shown, ...slider }: { label: string; shown: string; min: number; max: number; step: number; minStepsBetweenThumbs?: number; value: number[]; onValueChange: (v: number[]) => void }) {
  return (
    <div className="grid gap-2">
      <div className="flex justify-between gap-3 text-sm">
        <span>{label}</span>
        <span className="text-right text-muted-foreground tabular-nums">{shown}</span>
      </div>
      <Slider aria-label={label} {...slider} />
    </div>
  )
}

function AreaSliders({ area, onChange }: { area: Area; onChange: (change: Partial<Area>) => void }) {
  const { t } = useI18n()
  const { meters, place } = useMeters(1)
  const [from, to] = area.along
  const half = Math.max(HALF_LENGTH, Math.abs(from), Math.abs(to))
  return (
    <>
      <Row
        label={t('sideline.along')}
        shown={t('sideline.range', { from: place(from), to: place(to) })}
        min={-half}
        max={half}
        step={0.1}
        minStepsBetweenThumbs={MIN_STEPS}
        value={area.along}
        onValueChange={([a, b]) => onChange({ along: [a, b] })}
      />
      <Row
        label={t('sideline.off')}
        shown={t('sideline.range', { from: meters(area.off[0]), to: meters(area.off[1]) })}
        min={Math.min(0, area.off[0])}
        max={Math.max(STRIP, area.off[1])}
        step={0.1}
        minStepsBetweenThumbs={MIN_STEPS}
        value={area.off}
        onValueChange={([a, b]) => onChange({ off: [a, b] })}
      />
    </>
  )
}

function BenchSliders({ bench, onChange }: { bench: Bench; onChange: (change: Partial<Bench>) => void }) {
  const { t } = useI18n()
  const { meters, place } = useMeters(2)
  const half = Math.max(BENCH_HALF, ...bench.along.map(Math.abs))
  return (
    <>
      <Row label={t('benchSeats.along')} shown={bench.along.map(place).join(' · ')} min={-half} max={half} step={0.05} value={bench.along} onValueChange={(along) => onChange({ along })} />
      <Row label={t('sideline.off')} shown={meters(bench.off)} min={Math.min(0, bench.off)} max={Math.max(2 * STRIP, bench.off)} step={0.01} value={[bench.off]} onValueChange={([off]) => onChange({ off })} />
      <Row label={t('benchSeats.height')} shown={meters(bench.height)} min={Math.min(-1.5, bench.height)} max={Math.max(2.5, bench.height)} step={0.01} value={[bench.height]} onValueChange={([height]) => onChange({ height })} />
    </>
  )
}
