import { useQuery } from '@tanstack/react-query'
import { Undo2 } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Slider } from '@/components/ui/slider'
import { api } from '@/api/client'
import type { FieldValue, StadiumDetail } from '@/api/types'
import { Section } from '@/components/common/detail'
import { LoadingBlock } from '@/components/layout/LoadingBlock'
import { useI18n } from '@/i18n'
import { cn } from '@/lib/utils'
import { useToken } from '@/state/queries'

// Where the coaches stand (backend: f14mod.technical_areas). The value is [x1, y1, x2, y2] of the home coach, then of the
// away one, in cm of the game: x along the sideline from the middle, y across the pitch (the sideline is at 3400, the
// benches' side usually the negative one). The screen shows meters, seen from above like the 3D preview (its x is the
// game's mirrored).

export const TECHNICAL_AREAS = 'technical_areas'
const SIDELINE = 3400
const HALF_LENGTH = 52.5 // m: the areas may go to the end of the pitch
const STRIP = 12 // m shown off the sideline (more when an area is farther)
const MIN_STEPS = 5 // an area is at least 0.5 m each way (the slider's step is 0.1)
const COACHES = [
  { key: 'home', at: 0, fill: 'fill-sky-500/70 stroke-sky-300' },
  { key: 'away', at: 4, fill: 'fill-orange-500/70 stroke-orange-300' },
] as const

interface Area {
  /** m along the sideline, left to right on the screen (0 = the middle of the pitch) */
  along: [number, number]
  /** m from the sideline */
  off: [number, number]
}

const round = (v: number) => Math.round(v * 10) / 10

function areaOf(value: number[], at: number): Area {
  const [x1, y1, x2, y2] = value.slice(at, at + 4)
  const off = [Math.abs(y1), Math.abs(y2)].map((y) => round((y - SIDELINE) / 100)).sort((a, b) => a - b)
  const along = [-x1, -x2].map((x) => round(x / 100)).sort((a, b) => a - b)
  return { along: along as [number, number], off: off as [number, number] }
}

/** The value with one coach's area changed (it stays on the side of the pitch it is on). */
function withArea(value: number[], at: number, { along, off }: Area): number[] {
  const side = value[at + 1] < 0 ? -1 : 1
  const ys = off.map((m) => side * (SIDELINE + Math.round(m * 100))).sort((a, b) => b - a)
  const next = [...value]
  next.splice(at, 4, Math.round(-along[0] * 100), ys[0], Math.round(-along[1] * 100), ys[1])
  return next
}

export function StadiumTechnicalAreas({ stadium, value, onChange }: { stadium: StadiumDetail; value: FieldValue | undefined; onChange: (v: FieldValue) => void }) {
  const { t, lang } = useI18n()
  const token = useToken()
  const { data, error } = useQuery({
    queryKey: ['stadium-technical-areas', token, stadium.id, stadium.updated_at],
    queryFn: () => api.stadiumTechnicalAreas(stadium.id),
    enabled: !!token,
  })
  const own = Array.isArray(value) && value.length === 8 ? (value as number[]) : null
  const shown = own ?? data?.areas
  const meters = (v: number) => `${v.toLocaleString(lang, { minimumFractionDigits: 1, maximumFractionDigits: 1 })} m`
  const place = (v: number) => (v === 0 ? meters(0) : `${meters(Math.abs(v))} ${t(v < 0 ? 'technicalAreas.left' : 'technicalAreas.right')}`)
  return (
    <Section
      title={t('fieldGroup.technical')}
      description={t('technicalAreas.hint')}
      action={
        own && (
          <Button variant="outline" size="sm" onClick={() => onChange(null)}>
            <Undo2 /> {t('technicalAreas.automatic')}
          </Button>
        )
      }
    >
      {error ? (
        <p className="text-sm text-destructive">{(error as Error).message}</p>
      ) : !shown || !data ? (
        <LoadingBlock />
      ) : (
        <div className="grid gap-5">
          <p className={cn('text-sm', own ? 'font-medium text-primary' : 'text-muted-foreground')}>
            {own ? t('technicalAreas.source.own') : t(`technicalAreas.source.${data.source}`, { name: data.stadium_name ?? `#${data.stadium ?? ''}` })}
          </p>
          <TechnicalAreasDrawing value={shown} />
          <div className="grid gap-5 lg:grid-cols-2">
            {COACHES.map(({ key, at, fill }) => {
              const area = areaOf(shown, at)
              const set = (change: Partial<Area>) => onChange(withArea(shown, at, { ...area, ...change }))
              const maxOff = Math.max(STRIP, area.off[1])
              return (
                <div key={key} className="grid content-start gap-3">
                  <p className="flex items-center gap-2 text-sm font-medium">
                    <svg className="size-3" viewBox="0 0 10 10" aria-hidden>
                      <rect width="10" height="10" rx="2" className={fill} />
                    </svg>
                    {t(`technicalAreas.${key}`)}
                  </p>
                  <div className="grid gap-2">
                    <div className="flex justify-between gap-3 text-sm">
                      <span>{t('technicalAreas.along')}</span>
                      <span className="text-muted-foreground tabular-nums">{t('technicalAreas.range', { from: place(area.along[0]), to: place(area.along[1]) })}</span>
                    </div>
                    <Slider aria-label={t('technicalAreas.along')} min={-HALF_LENGTH} max={HALF_LENGTH} step={0.1} minStepsBetweenThumbs={MIN_STEPS} value={area.along} onValueChange={([a, b]) => set({ along: [round(a), round(b)] })} />
                  </div>
                  <div className="grid gap-2">
                    <div className="flex justify-between gap-3 text-sm">
                      <span>{t('technicalAreas.off')}</span>
                      <span className="text-muted-foreground tabular-nums">{t('technicalAreas.range', { from: meters(area.off[0]), to: meters(area.off[1]) })}</span>
                    </div>
                    <Slider aria-label={t('technicalAreas.off')} min={0} max={maxOff} step={0.1} minStepsBetweenThumbs={MIN_STEPS} value={area.off} onValueChange={([a, b]) => set({ off: [round(a), round(b)] })} />
                  </div>
                </div>
              )
            })}
          </div>
        </div>
      )}
    </Section>
  )
}

/** The benches' side of the pitch from above, with the two areas. */
function TechnicalAreasDrawing({ value }: { value: number[] }) {
  const { t } = useI18n()
  const areas = COACHES.map((c) => ({ ...c, ...areaOf(value, c.at), below: value[c.at + 1] > 0 }))
  const below = areas.every((a) => a.below) // the benches are on the near side of the preview
  const strip = Math.max(STRIP, ...areas.map((a) => a.off[1] + 1))
  const grass = 16
  const line = below ? grass : strip
  const width = 2 * HALF_LENGTH + 4
  return (
    <svg viewBox={`${-width / 2} 0 ${width} ${strip + grass}`} role="img" aria-label={t('fieldGroup.technical')} className="w-full rounded-md border bg-muted/40">
      <rect x={-HALF_LENGTH} y={below ? 0 : line} width={2 * HALF_LENGTH} height={grass} className="fill-emerald-700" />
      <g className="fill-none stroke-white/80" strokeWidth={0.25}>
        <line x1={-HALF_LENGTH} x2={HALF_LENGTH} y1={line} y2={line} />
        <line x1={0} x2={0} y1={below ? 0 : line} y2={below ? line : line + grass} />
        <line x1={-HALF_LENGTH} x2={-HALF_LENGTH} y1={below ? 0 : line} y2={below ? line : line + grass} />
        <line x1={HALF_LENGTH} x2={HALF_LENGTH} y1={below ? 0 : line} y2={below ? line : line + grass} />
      </g>
      {areas.map((a) => (
        <rect key={a.key} x={a.along[0]} width={a.along[1] - a.along[0]} y={below ? line + a.off[0] : line - a.off[1]} height={a.off[1] - a.off[0]} strokeWidth={0.2} className={a.fill}>
          <title>{t(`technicalAreas.${a.key}`)}</title>
        </rect>
      ))}
    </svg>
  )
}
