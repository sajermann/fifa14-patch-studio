import { AlertTriangle, Loader2 } from 'lucide-react'
import type { TournamentPreview } from '@/api/types'
import { Section } from '@/components/common/detail'
import { errorText, phaseNames, useDayText } from '@/components/tournament/rules'
import { useI18n } from '@/i18n'

/** What the rules on the screen give today: the teams, each phase with its first and last day, or why it cannot be made. */
export function TournamentSummary({ preview, busy }: { preview: TournamentPreview | undefined; busy: boolean }) {
  const { t, lang } = useI18n()
  const day = useDayText()
  const either = new Intl.ListFormat(lang, { type: 'disjunction' })
  const phases = preview?.phases ?? []
  const names = phaseNames(t, phases)
  return (
    <Section
      title={
        <span className="flex items-center gap-2">
          {t('tournament.summary')} {busy && <Loader2 className="size-4 animate-spin text-muted-foreground" />}
        </span>
      }
      description={t('tournament.summaryHint')}
    >
      {preview && (
        <div className="space-y-3 text-sm">
          <p>{t('tournament.teamsToday', { count: preview.teams })}</p>
          {preview.error && (
            <p className="flex items-start gap-1.5 text-amber-600 dark:text-amber-500">
              <AlertTriangle className="mt-0.5 size-4 shrink-0" /> {errorText(t, preview.error)}
            </p>
          )}
          <ol className="space-y-2">
            {phases.map((p, i) => (
              <li key={i} className="border-l-2 pl-3">
                <p className="font-medium">{names[i]}</p>
                <p className="text-xs text-muted-foreground">
                  {p.kind === 'groups' && p.sizes.length > 1
                    ? t('tournament.groupsOf', { count: p.sizes.length, sizes: either.format([...new Set(p.sizes)].map(String)) })
                    : t('tournament.teamsCount', { count: p.teams })}
                  {p.kind !== 'third' && ` · ${t(p.legs === 2 ? 'tournament.legs2' : 'tournament.legs1')}`}
                  {(p.kind === 'league' || p.kind === 'groups') && ` · ${t('tournament.roundsCount', { count: p.dates.length })}`}
                </p>
                <p className="text-xs text-muted-foreground tabular-nums">
                  {day(p.dates[0])}
                  {p.dates.length > 1 && ` – ${day(p.dates[p.dates.length - 1])}`}
                </p>
              </li>
            ))}
          </ol>
        </div>
      )}
    </Section>
  )
}
