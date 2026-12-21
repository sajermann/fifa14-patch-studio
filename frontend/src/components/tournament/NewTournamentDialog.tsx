import { useEffect, useState } from 'react'
import { api } from '@/api/client'
import type { TournamentFormat, TournamentOptions, TournamentRules } from '@/api/types'
import { CreateDialog } from '@/components/common/create'
import { Field } from '@/components/common/form'
import { Choice, Choices } from '@/components/tournament/parts'
import { CUP_MODEL, DAY_MODELS, FORMATS, tidy, useTournamentOptions } from '@/components/tournament/rules'
import { DayModelChoice } from '@/components/tournament/TournamentCalendar'
import { Input } from '@/components/ui/input'
import { useI18n, type MessageKey } from '@/i18n'

const INTERNATIONAL = 'international'
const ALL_LEAGUES = 'all'

/** Where the teams come from at first: the country's first division for a league, every league for the others. */
const usualSource = (options: TournamentOptions | undefined, format: TournamentFormat, country: string) => {
  const first = options?.leagues.find((l) => l.teams > 0 && l.countries.includes(Number(country)))
  return format === 'league' && first ? String(first.id) : ALL_LEAGUES
}

/** "New tournament", like "New league": the name and what its rules start from (the tournament's page refines them).
 * `league` = opened from a league: a league tournament with its teams. */
export function NewTournamentDialog({ open, onOpenChange, pending, league, onCreate }: { open: boolean; onOpenChange: (o: boolean) => void; pending: boolean; league?: number | null; onCreate: (t: { name: string; rules: TournamentRules }) => void }) {
  const { t } = useI18n()
  const options = useTournamentOptions(open).data
  const [format, setFormat] = useState<TournamentFormat>('league')
  const [country, setCountry] = useState('')
  const [source, setSource] = useState(ALL_LEAGUES)
  const [model, setModel] = useState(DAY_MODELS[0].id)
  const [first, setFirst] = useState('')
  const [preparing, setPreparing] = useState(false)
  const leagues = (options?.leagues ?? []).filter((l) => l.countries.includes(Number(country)))
  useEffect(() => {
    if (!open || !options) return
    const from = options.leagues.find((l) => l.id === league)
    const start = String(from?.countries[0] ?? options.countries[0]?.id ?? INTERNATIONAL)
    setFormat('league')
    setModel(DAY_MODELS[0].id)
    setFirst(`${options.year}-02-01`)
    setCountry(start)
    setSource(from ? String(from.id) : usualSource(options, 'league', start))
  }, [open, options, league])
  const pickFormat = (f: TournamentFormat) => {
    setFormat(f)
    setSource(usualSource(options, f, country))
    setModel(f === 'league' ? DAY_MODELS[0].id : CUP_MODEL)
  }
  const create = async (name: string) => {
    const days = DAY_MODELS.find((m) => m.id === model) ?? DAY_MODELS[0]
    const rules: TournamentRules = tidy({
      format,
      country: country === INTERNATIONAL ? undefined : Number(country),
      teams: country === INTERNATIONAL ? { mode: 'teams' } : source === ALL_LEAGUES ? { mode: 'auto' } : { mode: 'leagues', leagues: [Number(source)] },
      calendar: tidy({ first: first || undefined, main: days.main, mid: days.mid, spread: days.spread }),
    })
    if (format === 'stages') {
      // the first ready-made format that fits the teams of today (none yet: chosen in the Format tab)
      setPreparing(true)
      try {
        const { presets } = await api.previewTournament(0, rules)
        rules.stages = Object.values(presets).find((p) => p) ?? undefined
      } catch {
        /* the tournament's page says what is missing */
      } finally {
        setPreparing(false)
      }
    }
    onCreate({ name, rules: tidy(rules) })
  }
  return (
    <CreateDialog
      open={open}
      onOpenChange={onOpenChange}
      title={t('tournament.new')}
      description={t('tournament.newHint')}
      label={t('tournamentName.full')}
      maxLength={60}
      pending={pending || preparing}
      onCreate={(name) => void create(name)}
    >
      <div className="space-y-4 pt-2">
        <Choices value={format} onChange={pickFormat} options={FORMATS.map((f) => ({ value: f, label: t(`tournament.format.${f}` as MessageKey), hint: t(`tournament.format.${f}Hint` as MessageKey) }))} />
        <div className="grid gap-4 sm:grid-cols-2">
          <Choice
            label={t('col.country')}
            value={country}
            onChange={(id) => {
              setCountry(id)
              setSource(usualSource(options, format, id))
            }}
            options={[{ value: INTERNATIONAL, label: t('tournament.international') }, ...(options?.countries ?? []).map((c) => ({ value: String(c.id), label: c.name }))]}
          />
          {country === INTERNATIONAL ? (
            <p className="self-center text-xs text-muted-foreground">{t('tournament.internationalTeamsHint')}</p>
          ) : (
            <Choice
              label={t('col.teams')}
              value={source}
              onChange={setSource}
              options={[{ value: ALL_LEAGUES, label: t('tournament.teams.auto') }, ...leagues.map((l) => ({ value: String(l.id), label: `${l.name} (${l.teams})` }))]}
            />
          )}
          <DayModelChoice rules={{ format }} value={model} onChange={setModel} />
          <Field label={t('tournament.first')}>
            <Input type="date" value={first} min={options && `${options.year}-01-01`} max={options && `${options.year + 1}-06-30`} onChange={(e) => setFirst(e.target.value)} />
          </Field>
        </div>
      </div>
    </CreateDialog>
  )
}
