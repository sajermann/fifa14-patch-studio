import { Dices, Minus, Plus, Scale, Trash2 } from 'lucide-react'
import type { TournamentFormat as Format, TournamentOptions, TournamentPreset, TournamentPreview, TournamentRules, TournamentStage } from '@/api/types'
import { Section } from '@/components/common/detail'
import { Field, NumberInput } from '@/components/common/form'
import { Choice, Choices, Legs, Toggle } from '@/components/tournament/parts'
import { FORMATS, MAX_GROUPS, evenGroups, teamsOfStages, tidy } from '@/components/tournament/rules'
import { Button } from '@/components/ui/button'
import { useI18n, type MessageKey } from '@/i18n'

const PRESETS: TournamentPreset[] = ['groups_knockout', 'two_group_phases', 'final_group', 'group_winners_final']
const NONE = 'none'

type Change = (change: Partial<TournamentRules>) => void

function LeagueRules({ rules, options, onChange, onDraw }: { rules: TournamentRules; options: TournamentOptions | undefined; onChange: Change; onDraw: () => void }) {
  const { t } = useI18n()
  const league = rules.league ?? {}
  const set = (change: Partial<NonNullable<TournamentRules['league']>>) => onChange({ league: tidy({ ...league, ...change }) })
  const others = (options?.leagues ?? []).filter((l) => rules.country === undefined || l.countries.includes(rules.country))
  const places = (count: 'promoted' | 'relegated', to: 'promotion' | 'relegation') => (
    <div className="grid gap-4 sm:grid-cols-2">
      <Field label={t(`tournament.${count}`)}>
        <NumberInput value={league[count] ?? 0} min={0} max={32} onChange={(v) => set({ [count]: Math.min(32, Math.max(0, Math.round(v ?? 0))) })} />
      </Field>
      <Choice
        label={t(`tournament.${to}`)}
        value={league[to] ? String(league[to]) : NONE}
        onChange={(v) => set({ [to]: v === NONE ? undefined : Number(v) })}
        options={[{ value: NONE, label: t('field.none') }, ...others.map((l) => ({ value: String(l.id), label: l.name }))]}
      />
    </div>
  )
  return (
    <>
      <Section title={t('tournament.games')}>
        <div className="space-y-4">
          <Choice
            label={t('tournament.turns')}
            className="max-w-sm"
            value={String(league.turns ?? 2)}
            onChange={(v) => set({ turns: v === '1' ? 1 : 2 })}
            options={[
              { value: '1', label: t('tournament.turns1') },
              { value: '2', label: t('tournament.turns2') },
            ]}
          />
          <Toggle label={t('tournament.table')} hint={t('tournament.tableHint')} checked={league.table ?? true} onChange={(v) => set({ table: v })} />
          {(league.table ?? true) && (
            <div className="flex flex-wrap items-center gap-3">
              <Button variant="outline" size="sm" onClick={onDraw}>
                <Dices /> {t('tournament.drawGames')}
              </Button>
              <p className="text-xs text-muted-foreground">{t('tournament.drawGamesHint')}</p>
            </div>
          )}
        </div>
      </Section>
      <Section title={t('tournament.places')} description={t('tournament.placesHint')}>
        <div className="space-y-4">
          {places('promoted', 'promotion')}
          {places('relegated', 'relegation')}
        </div>
      </Section>
    </>
  )
}

function CupRules({ rules, options, preview, onChange }: { rules: TournamentRules; options: TournamentOptions | undefined; preview: TournamentPreview | undefined; onChange: Change }) {
  const { t } = useI18n()
  const cup = rules.cup ?? {}
  const set = (change: Partial<NonNullable<TournamentRules['cup']>>) => onChange({ cup: tidy({ ...cup, ...change }) })
  const leagues = preview?.leagues ?? []
  return (
    <>
      <Section title={t('tournament.games')} description={t('tournament.cupHint')}>
        <div className="space-y-4">
          <div className="grid gap-4 sm:grid-cols-3">
            <Legs label={t('tournament.firstLegs')} value={cup.first_legs ?? 1} onChange={(v) => set({ first_legs: v })} />
            <Legs label={t('tournament.midLegs')} value={cup.legs ?? 2} onChange={(v) => set({ legs: v })} />
            <Legs label={t('tournament.finalLegs')} value={cup.final_legs ?? 1} onChange={(v) => set({ final_legs: v })} />
          </div>
          <Toggle label={t('tournament.thirdPlace')} hint={t('tournament.thirdPlaceHint')} checked={!!cup.third_place} onChange={(v) => set({ third_place: v })} />
          <p className="text-xs text-muted-foreground">{t('tournament.bracketHint')}</p>
        </div>
      </Section>
      {(leagues.length > 1 || cup.enter) && (
        <Section title={t('tournament.enter')} description={t('tournament.enterHint')}>
          <div className="space-y-4">
            <Toggle
              label={t('tournament.enterChoose')}
              checked={!!cup.enter}
              // the strongest league enters later, as a start to change
              onChange={(v) => set({ enter: v ? Object.fromEntries(leagues.map((l, i) => [String(l.id), i === 0 ? 2 : 1])) : undefined })}
            />
            {cup.enter && (
              <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
                {leagues.map((l) => (
                  <Choice
                    key={l.id}
                    label={`${options?.leagues.find((x) => x.id === l.id)?.name ?? `#${l.id}`} (${l.teams})`}
                    value={String(cup.enter?.[String(l.id)] ?? 1)}
                    onChange={(v) => set({ enter: { ...cup.enter, [String(l.id)]: Number(v) } })}
                    options={[1, 2, 3, 4, 5, 6].map((n) => ({ value: String(n), label: t('tournament.round.number', { number: n }) }))}
                  />
                ))}
              </div>
            )}
          </div>
        </Section>
      )}
    </>
  )
}

function GroupsEditor({ stage, teams, first, last, onChange }: { stage: TournamentStage; teams: number; first: boolean; last: boolean; onChange: (s: TournamentStage) => void }) {
  const { t } = useI18n()
  const sizes = stage.sizes ?? []
  const total = sizes.reduce((a, b) => a + b, 0)
  const set = (change: Partial<TournamentStage>) => onChange(tidy({ ...stage, ...change }))
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        {sizes.map((n, i) => (
          <label key={i} className="flex items-center gap-1.5 text-sm">
            {sizes.length > 1 && <span className="text-muted-foreground">{'ABCDEFGHIJKL'[i]}</span>}
            <NumberInput value={n} min={2} max={64} className="h-8 w-16" onChange={(v) => set({ sizes: sizes.map((x, k) => (k === i ? Math.max(0, Math.round(v ?? 0)) : x)) })} />
          </label>
        ))}
        {(!last || sizes.length > 1) && (
          <>
            <Button variant="outline" size="icon-sm" disabled={sizes.length <= 1} aria-label={t('tournament.lessGroups')} title={t('tournament.lessGroups')} onClick={() => set({ sizes: evenGroups(teams, sizes.length - 1) })}>
              <Minus />
            </Button>
            <Button variant="outline" size="icon-sm" disabled={sizes.length >= MAX_GROUPS} aria-label={t('tournament.moreGroups')} title={t('tournament.moreGroups')} onClick={() => set({ sizes: evenGroups(teams, sizes.length + 1) })}>
              <Plus />
            </Button>
          </>
        )}
        {total !== teams && teams > 0 && sizes.length > 0 && (
          <Button variant="outline" size="sm" onClick={() => set({ sizes: evenGroups(teams, sizes.length) })}>
            <Scale /> {t('tournament.evenGroups', { count: teams })}
          </Button>
        )}
      </div>
      <p className="text-xs text-muted-foreground">{t('tournament.groupSizesHint', { total, teams })}</p>
      <div className="grid gap-4 sm:grid-cols-2">
        <Choice
          label={t('tournament.turns')}
          value={String(stage.turns ?? 1)}
          onChange={(v) => set({ turns: v === '2' ? 2 : 1 })}
          options={[
            { value: '1', label: t('tournament.turns1') },
            { value: '2', label: t('tournament.turns2') },
          ]}
        />
        {!last && (
          <Field label={t('tournament.qualify')}>
            <NumberInput value={stage.qualify} min={1} max={8} onChange={(v) => set({ qualify: v === undefined ? undefined : Math.round(v) })} />
          </Field>
        )}
      </div>
      {first && <Toggle label={t('tournament.drawGroups')} hint={t('tournament.drawGroupsHint')} checked={!!stage.draw} onChange={(v) => set({ draw: v })} />}
      {last && <p className="text-sm text-muted-foreground">{t('tournament.lastGroupHint')}</p>}
    </div>
  )
}

/** The same phases, whatever the order of their keys. */
const sameStages = (a: TournamentStage[], b: TournamentStage[]) => {
  const text = (list: TournamentStage[]) => JSON.stringify(list.map((s) => Object.entries(tidy(s)).sort(([x], [y]) => x.localeCompare(y))))
  return text(a) === text(b)
}

function StagesRules({ rules, preview, onChange }: { rules: TournamentRules; preview: TournamentPreview | undefined; onChange: Change }) {
  const { t } = useI18n()
  const stages = rules.stages ?? []
  const teams = preview?.teams ?? 0
  const counts = teamsOfStages(stages, teams)
  const set = (next: TournamentStage[]) => onChange({ stages: next })
  const chosen = PRESETS.find((p) => preview?.presets[p] && sameStages(preview.presets[p], stages))
  const ended = stages.some((s) => s.kind === 'knockout')
  // a new phase: the last group so far lets its best ones go on
  const going = (qualify: number) => stages.map((s) => (s.kind === 'groups' && !s.qualify ? { ...s, qualify: Math.min(qualify, ...(s.sizes ?? [qualify])) } : s))
  const addGroups = () => {
    const before = going(1)
    const last = before[before.length - 1]
    const n = last ? (last.sizes?.length ?? 0) * (last.qualify ?? 1) : teams
    set([...before, { kind: 'groups', sizes: [Math.max(2, n)], turns: 1 }])
  }
  return (
    <>
      <Section title={t('tournament.presets')} description={t('tournament.presetsHint')}>
        <Choices
          className="sm:grid-cols-2"
          value={chosen}
          onChange={(p) => preview?.presets[p] && set(preview.presets[p])}
          options={PRESETS.map((p) => ({
            value: p,
            label: t(`tournament.preset.${p}` as MessageKey),
            hint: `${t(`tournament.preset.${p}Hint` as MessageKey)}${preview && !preview.presets[p] ? ` ${t(`tournament.presetNeeds.${p}` as MessageKey)}` : ''}`,
            disabled: !preview?.presets[p],
          }))}
        />
      </Section>
      {stages.map((s, i) => {
        const last = i === stages.length - 1
        const change = (next: TournamentStage) => set(stages.map((x, k) => (k === i ? next : x)))
        return (
          <Section
            key={i}
            title={`${i + 1}. ${t(s.kind === 'knockout' ? 'tournament.stage.knockout' : last ? 'tournament.round.lastGroup' : 'tournament.stage.groups')}`}
            description={t('tournament.teamsCount', { count: counts[i] })}
            action={
              <Button variant="ghost" size="sm" onClick={() => set(stages.filter((_, k) => k !== i))}>
                <Trash2 /> {t('common.remove')}
              </Button>
            }
          >
            {s.kind === 'groups' ? (
              <GroupsEditor stage={s} teams={counts[i]} first={i === 0} last={last} onChange={change} />
            ) : (
              <div className="space-y-4">
                <div className="grid gap-4 sm:grid-cols-2">
                  <Legs label={t('tournament.midLegs')} value={s.legs ?? 1} onChange={(v) => change({ ...s, legs: v })} />
                  <Legs label={t('tournament.finalLegs')} value={s.final_legs ?? 1} onChange={(v) => change({ ...s, final_legs: v })} />
                </div>
                <Toggle label={t('tournament.thirdPlace')} hint={t('tournament.thirdPlaceHint')} checked={!!s.third_place} onChange={(v) => change({ ...s, third_place: v })} />
                <p className="text-xs text-muted-foreground">{t('tournament.bracketHint')}</p>
              </div>
            )}
          </Section>
        )
      })}
      {!ended && (
        <div className="flex flex-wrap gap-2">
          <Button variant="outline" size="sm" onClick={addGroups}>
            <Plus /> {t('tournament.addGroups')}
          </Button>
          <Button variant="outline" size="sm" onClick={() => set([...going(2), { kind: 'knockout', legs: 1, final_legs: 1, third_place: false }])}>
            <Plus /> {t('tournament.addKnockout')}
          </Button>
        </div>
      )}
    </>
  )
}

/** The format of a tournament: a league, a knockout cup, or groups and knockout put together phase by phase. */
export function TournamentFormat({ rules, options, preview, onChange }: { rules: TournamentRules; options: TournamentOptions | undefined; preview: TournamentPreview | undefined; onChange: Change }) {
  const { t } = useI18n()
  const format = rules.format ?? 'league'
  const pick = (next: Format) => {
    if (next === format) return
    const calendar = rules.calendar ?? {}
    onChange({
      format: next,
      // a round spread over two days is only for leagues; dates chosen by hand are of the old format's rounds
      calendar: tidy({ ...calendar, spread: next === 'league' ? calendar.spread : false, dates: undefined }),
      ...(next === 'stages' && !rules.stages?.length && preview ? { stages: PRESETS.map((p) => preview.presets[p]).find(Boolean) ?? undefined } : {}),
    })
  }
  return (
    <div className="space-y-4">
      <Section title={t('tournament.format')}>
        <Choices value={format} onChange={pick} options={FORMATS.map((f) => ({ value: f, label: t(`tournament.format.${f}` as MessageKey), hint: t(`tournament.format.${f}Hint` as MessageKey) }))} />
      </Section>
      {format === 'league' && <LeagueRules rules={rules} options={options} onChange={onChange} onDraw={() => onChange({ seed: 1 + Math.floor(Math.random() * 999999999) })} />}
      {format === 'cup' && <CupRules rules={rules} options={options} preview={preview} onChange={onChange} />}
      {format === 'stages' && <StagesRules rules={rules} preview={preview} onChange={onChange} />}
    </div>
  )
}
