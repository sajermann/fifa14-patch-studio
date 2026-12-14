import type { ProjectIssue } from '@/api/types'
import { hasMessage, type MessageKey, type TFunction } from '@/i18n'

/** One part of a face in the interface language ("eyes"). */
export function facePartLabel(t: TFunction, part: string) {
  return hasMessage(`faces.part.${part}`) ? t(`faces.part.${part}` as MessageKey) : part
}

/** The parts of a face in the interface language, joined ("eyes, hair (3D model)"). */
export function facePartsText(t: TFunction, parts: readonly string[]) {
  return parts.map((p) => facePartLabel(t, p)).join(', ')
}

/** Validation message in the interface language (by code + params), else the code. */
export function issueText(t: TFunction, issue: ProjectIssue) {
  // an issue of one kind (the patch's limits: issue.field = the kind) may have its own text: issue.<code>.<kind>
  const own = issue.field ? `issue.${issue.code}.${issue.field}` : ''
  const key = own && hasMessage(own) ? own : `issue.${issue.code}`
  const params: Record<string, string | number | string[]> = { ...issue.params }
  if (Array.isArray(issue.params.parts)) params.parts = facePartsText(t, issue.params.parts as string[])
  // the missing fields of a team made from scratch, by their labels ("Color 1, Rival")
  if (Array.isArray(issue.params.fields))
    params.fields = (issue.params.fields as string[]).map((f) => (hasMessage(`field.${f}`) ? t(`field.${f}` as MessageKey) : f)).join(', ')
  return hasMessage(key) ? t(key as MessageKey, params) : issue.code
}

/** The page of the league/team/player/stadium of an issue, with its label ("Time: Nome"); null for a project-wide issue. */
export function issueLink(t: TFunction, issue: ProjectIssue) {
  if (!issue.kind || issue.id === null) return null
  const name = issue.name || `#${issue.id}`
  const label = {
    league: 'issues.linkLeague',
    team: 'issues.linkTeam',
    player: 'issues.linkPlayer',
    stadium: 'issues.linkStadium',
    adboard: 'issues.linkAdboard',
    tournament: 'issues.linkTournament',
    boot: 'issues.linkBoot',
    glove: 'issues.linkGlove',
    ball: 'issues.linkBall',
    eyes: 'issues.linkEyes',
    hair: 'issues.linkHair',
    beard: 'issues.linkBeard',
    numberfont: 'issues.linkNumberFont',
    namefont: 'issues.linkNameFont',
  }[issue.kind] as MessageKey
  const own: Record<string, string> = { eyes: 'eyes', hair: 'hair', beard: 'beards', numberfont: 'fonts/number', namefont: 'fonts/name' }
  const page = own[issue.kind] ?? `${issue.kind}s`
  return { label: t(label, { name }), to: `/${page}/${issue.id}` }
}
