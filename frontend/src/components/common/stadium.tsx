import { Box, Check, ChevronUp, CloudRain, LoaderCircle, Moon, Snowflake, Sun, X, type LucideIcon } from 'lucide-react'
import { lazy, Suspense } from 'react'
import { Link } from 'react-router-dom'
import { Button } from '@/components/ui/button'
import type { StadiumInfo } from '@/api/types'
import { Badge, Facts, RawTable, Section } from '@/components/common/detail'
import { ErrorBoundary } from '@/components/common/ErrorBoundary'
import { StadiumImage } from '@/components/common/pictures'
import type { SidelineValue } from '@/components/common/SidelineFigures'
import { hasMessage, useI18n, type MessageKey } from '@/i18n'
import type { useFrom } from '@/lib/back'
import { cn } from '@/lib/utils'

const StadiumPreview = lazy(() => import('@/components/common/StadiumPreview')) // three.js only loads when asked

/** The stadium in 3D, built only when asked (a big stadium is tens of MB and takes seconds); `open` lives in the page,
 * which gives it half of the height when open. Without `setOpen` it is always open, with no button (the team's
 * stadium tab, like the face and kit previews). */
export function Stadium3D({
  stadium,
  open,
  setOpen,
  className,
  sideline,
  focus,
}: {
  stadium: StadiumInfo
  open: boolean
  setOpen?: (v: boolean) => void
  className?: string
  /** the coaches and the substitutes to draw in it */
  sideline?: SidelineValue
  focus?: number
}) {
  const { t } = useI18n()
  return (
    <Section
      scroll={open}
      className={className}
      title={t('stadium3d.title')}
      action={
        stadium.times.length > 0 &&
        setOpen &&
        (open ? (
          <Button size="sm" variant="outline" onClick={() => setOpen(false)}>
            <ChevronUp /> {t('stadium3d.close')}
          </Button>
        ) : (
          <Button size="sm" onClick={() => setOpen(true)}>
            <Box /> {t('preview.show3d')}
          </Button>
        ))
      }
    >
      {!stadium.times.length ? (
        <p className="text-sm text-muted-foreground">{t('stadium3d.none')}</p>
      ) : open ? (
        <div className="flex h-full min-h-48 flex-col gap-2">
          <div className="min-h-0 flex-1 overflow-hidden rounded-md bg-muted">
            <ErrorBoundary resetKey={stadium.id} what="preview">
              <Suspense
                fallback={
                  <div className="flex size-full items-center justify-center text-muted-foreground">
                    <LoaderCircle className="size-6 animate-spin" />
                  </div>
                }
              >
                <StadiumPreview key={stadium.id} id={stadium.id} times={stadium.times} sideline={sideline} focus={focus} />
              </Suspense>
            </ErrorBoundary>
          </div>
          <p className="text-xs text-muted-foreground">{t(sideline ? 'stadium3d.sidelineHint' : 'stadium3d.hint')}</p>
        </div>
      ) : (
        <p className="text-sm text-muted-foreground">{t('stadium3d.ask')}</p>
      )}
    </Section>
  )
}

const DAY = 1
const NIGHT = 3

/** What the match screen offers in the stadium: day, night, rain and snow, each with a tick or a cross. Rain or snow
 * allowed at only one of the times says which. */
function StadiumConditions({ conditions }: { conditions: StadiumInfo['conditions'] }) {
  const { t } = useI18n()
  if (!conditions.length) return <>{t('stadium.noConditions')}</>
  const times = conditions.map((c) => c.time_of_day)
  const only = (flag: 'rain' | 'snow') => {
    const at = conditions.filter((c) => c[flag]).map((c) => c.time_of_day)
    if (!at.length || at.length === conditions.length || at.length > 1) return undefined
    return at[0] === DAY ? t('stadium.cond.onlyDay') : at[0] === NIGHT ? t('stadium.cond.onlyNight') : undefined
  }
  const items: { icon: LucideIcon; label: string; on: boolean; note?: string }[] = [
    { icon: Sun, label: t('stadium.cond.day'), on: times.includes(DAY) },
    { icon: Moon, label: t('stadium.cond.night'), on: times.includes(NIGHT) },
    { icon: CloudRain, label: t('stadium.cond.rain'), on: conditions.some((c) => c.rain), note: only('rain') },
    { icon: Snowflake, label: t('stadium.cond.snow'), on: conditions.some((c) => c.snow), note: only('snow') },
  ]
  return (
    <span className="flex flex-wrap gap-1.5">
      {items.map(({ icon: Icon, label, on, note }) => (
        <span
          key={label}
          title={`${label}: ${t(on ? 'stadium.cond.yes' : 'stadium.cond.no')}${note ? ` (${note})` : ''}`}
          className={cn('inline-flex items-center gap-1 rounded-md border px-1.5 py-0.5 text-xs', !on && 'text-muted-foreground')}
        >
          <Icon className="size-3.5" />
          {label}
          {note && <span className="text-muted-foreground">({note})</span>}
          {on ? <Check className="size-3.5 text-emerald-600 dark:text-emerald-400" /> : <X className="size-3.5 text-destructive" />}
        </span>
      ))}
    </span>
  )
}

/** Data of the stadium on top, its menu pictures below one another (a click opens them big; `picture` = drawn by the
 * caller, e.g. with buttons); `grid` = three columns
 * on wide screens, the data in the first and the pictures two per row in the other two, cut to the part with the
 * stadium (the game's pictures have black sides). `action` = buttons in the box's header, `notice` = a line above. */
export function StadiumDetails({
  stadium: s,
  customName,
  title,
  className,
  scroll,
  grid,
  action,
  notice,
  picture,
  linkState,
}: {
  stadium: StadiumInfo
  customName?: string | null
  title?: string
  className?: string
  scroll?: boolean
  grid?: boolean
  action?: React.ReactNode
  notice?: React.ReactNode
  linkState?: ReturnType<typeof useFrom>['state']
  /** each menu picture drawn by the caller instead (the stadium screen: with its buttons to replace it) */
  picture?: (variant: number) => React.ReactNode
}) {
  const { t } = useI18n()
  const stadiumTitle = t('section.stadium', { name: s.name })
  const cardTitle = linkState ? (
    <Link to={`/stadiums/${s.id}`} state={linkState} className="underline-offset-4 hover:underline focus-visible:underline">
      {stadiumTitle}
    </Link>
  ) : stadiumTitle
  const names = Object.entries(s.names).filter(([key]) => customName === undefined || key !== 'database')
  return (
    <Section scroll={scroll} className={className} title={title ?? cardTitle} action={action}>
      {notice}
      <div className={grid ? 'grid items-start gap-4 lg:grid-cols-3' : undefined}>
        <Facts
          items={[
            ...names.map(([k, v]): [string, React.ReactNode] => [
              hasMessage(`stadiumName.${k}`) ? t(`stadiumName.${k}` as MessageKey) : k,
              v,
            ]),
            ...(customName !== undefined ? [[t('stadium.customName'), customName || '—'] as [string, React.ReactNode]] : []),
            [t('stadium.capacity'), s.capacity?.toLocaleString() ?? '—'],
            [t('stadium.yearBuilt'), s.year_built || '—'],
            [t('stadium.conditions'), <StadiumConditions key="w" conditions={s.conditions} />],
            [
              t('col.country'),
              s.country_id !== null && s.country ? (
                <Link key="c" to={`/countries/${s.country_id}`} state={linkState} className="underline-offset-4 hover:underline focus-visible:underline">
                  {s.country}
                </Link>
              ) : (
                '—'
              ),
            ],
            [
              t('stadium.homeTeam'),
              s.home_team ? (
                <Link key="h" to={`/teams/${s.home_team.id}`} state={linkState} className="underline-offset-4 hover:underline focus-visible:underline">
                  {s.home_team.name}
                </Link>
              ) : (
                t('stadium.noHomeTeam')
              ),
            ],
            [t('stadium.teamCount'), s.team_count],
            [t('col.id'), s.id],
          ]}
        />
        <div className={grid ? 'grid content-start gap-3 sm:grid-cols-2 lg:col-span-2' : 'mt-4 space-y-3'}>
          {s.pictures.length ? (
            s.pictures.map((v) =>
              picture ? (
                <div key={v}>{picture(v)}</div>
              ) : (
              <figure key={v} className="space-y-1">
                <StadiumImage
                  id={s.id}
                  variant={v}
                  size={512}
                  zoom
                  className={cn('w-full rounded border bg-muted/40', grid ? 'aspect-[23/10] object-cover' : 'aspect-[981/278]')}
                />
                <figcaption className="text-xs text-muted-foreground">{t('stadium.picture', { variant: v })}</figcaption>
              </figure>
              ),
            )
          ) : (
            <p className="text-sm text-muted-foreground">{t('stadium.noPictures')}</p>
          )}
        </div>
      </div>
    </Section>
  )
}

/** The files of the stadium and its database row (for whoever needs them; not the center of the screen). */
export function StadiumDatabase({ stadium: s, className }: { stadium: StadiumInfo; className?: string }) {
  const { t } = useI18n()
  return (
    <div className={cn('grid items-start gap-4 xl:grid-cols-2', className)}>
      <Section title={t('stadium.files', { count: s.files.length })}>
        <p className="mb-3 text-xs text-muted-foreground">{t('stadium.filesHint')}</p>
        <ul className="space-y-1 text-xs">
          {s.files.map((f) => (
            <li key={f.path} className="flex items-center gap-2">
              <span className="min-w-0 flex-1 truncate font-mono">{f.path}</span>
              <Badge>{f.where ?? '—'}</Badge>
            </li>
          ))}
          {!s.files.length && <li className="text-muted-foreground">{t('stadium.noFiles')}</li>}
        </ul>
      </Section>
      <Section title={t('section.rawRow', { table: 'stadiums' })}>
        <RawTable raw={s.raw} />
      </Section>
    </div>
  )
}
