import { CircleAlert, Hammer, Wrench } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import type { ProjectIssue } from '@/api/types'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Label } from '@/components/ui/label'
import { ScrollArea } from '@/components/ui/scroll-area'
import { hasMessage, useI18n, type MessageKey } from '@/i18n'
import { issueLink, issueText } from '@/lib/issues'

// The build dialog (new in this Studio: the Street Studio builds or refuses). Some errors can be got past for one
// build: the backend gives them `params.action` (f14api.limits: '<kind>:substitute' = the items over the patch's
// limit become the game's most used one, or each the closest one: the hair, the kit numbers by their color). The user ticks the action; the
// build applies it and saves nothing. A new kind only needs its texts (buildActions.<kind>.*) and its page here.

/** The page of each kind's items (the "see them" link of its action). */
const KIND_PAGES: Record<string, string> = {
  boot: '/boots', glove: '/gloves', ball: '/balls', eyes: '/eyes', hair: '/hair', beard: '/beards', numberfont: '/fonts', namefont: '/fonts',
}

/** The build action an issue offers, or null (an error that must be fixed). */
export function buildActionOf(issue: ProjectIssue): string | null {
  const action = issue.params?.action
  return issue.severity === 'error' && typeof action === 'string' ? action : null
}

/** The errors the build stops at: those an action gets past, and the others. */
export function buildBlockers(issues: ProjectIssue[]) {
  const errors = issues.filter((i) => i.severity === 'error')
  return { actionable: errors.filter((i) => buildActionOf(i)), others: errors.filter((i) => !buildActionOf(i)) }
}

function kindText(t: ReturnType<typeof useI18n>['t'], kind: string, key: string, vars: Record<string, string | number>) {
  const own = `buildActions.${kind}.${key}`
  return t((hasMessage(own) ? own : `buildActions.any.${key}`) as MessageKey, vars)
}

/** One error a build action gets past: what is over the limit, and the action's checkbox. */
function ActionCard({ issue, checked, onChange, onNavigate }: {
  issue: ProjectIssue
  checked: boolean
  onChange: (v: boolean) => void
  onNavigate: () => void
}) {
  const { t } = useI18n()
  const p = issue.params as unknown as { over: number[]; capacity: number; total: number; substitute: number | null; over_uses: number; count?: number; color_off?: number }
  const kind = issue.field ?? '' // the limited kind (backend f14api.limits)
  const vars = { count: p.count ?? p.over.length, off: p.color_off ?? 0, capacity: p.capacity, total: p.total, players: p.over_uses, substitute: p.substitute ?? '—' }
  const id = `build-action-${kind}`
  return (
    <div className="space-y-3 rounded-lg border border-destructive/40 bg-destructive/5 p-4">
      <div className="flex items-start gap-2">
        <CircleAlert className="mt-0.5 size-4 shrink-0 text-destructive" />
        <div className="space-y-1">
          <p className="text-sm font-medium">{kindText(t, kind, 'over', vars)}</p>
          <p className="text-xs text-muted-foreground">{kindText(t, kind, 'overDetail', vars)}</p>
          {KIND_PAGES[kind] && (
            <Link to={KIND_PAGES[kind]} onClick={onNavigate} className="text-xs font-medium underline-offset-4 hover:underline">
              {kindText(t, kind, 'see', vars)}
            </Link>
          )}
        </div>
      </div>
      <div className="flex items-start gap-2 rounded-md bg-background p-3">
        <Checkbox id={id} checked={checked} onCheckedChange={(v) => onChange(v === true)} className="mt-0.5" />
        <div className="space-y-1">
          <Label htmlFor={id} className="cursor-pointer leading-snug">
            {kindText(t, kind, 'substitute', vars)}
          </Label>
          <p className="text-xs text-muted-foreground">{kindText(t, kind, 'substituteHint', vars)}</p>
          {/* the kit numbers: nothing in the patch has these colors, the eye tells them apart */}
          {!!p.color_off && (
            <p className="flex items-start gap-1.5 text-xs font-medium text-destructive">
              <CircleAlert className="mt-0.5 size-3.5 shrink-0" /> {t('buildActions.colorOff', vars)}
            </p>
          )}
        </div>
      </div>
    </div>
  )
}

/** Opened by "Gerar patch" when the build has errors: the actions that get past some of them (one checkbox each, for
 * this build only) and the errors that must be fixed first. "Gerar patch" here runs once every error is got past. */
export function BuildActionsDialog({ open, onOpenChange, issues, onBuild }: {
  open: boolean
  onOpenChange: (v: boolean) => void
  issues: ProjectIssue[]
  onBuild: (actions: string[]) => void
}) {
  const { t } = useI18n()
  const { actionable, others } = buildBlockers(issues)
  const [picked, setPicked] = useState<Record<string, boolean>>({})
  useEffect(() => {
    if (open) setPicked({}) // never remembered: each build asks again
  }, [open])
  const actions = actionable.map((i) => buildActionOf(i)!)
  const ready = others.length === 0 && actions.every((a) => picked[a])
  const close = () => onOpenChange(false)
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent width="lg">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <Wrench className="size-4" /> {t('buildActions.title')}
          </DialogTitle>
          <DialogDescription>{t('buildActions.description')}</DialogDescription>
        </DialogHeader>
        <ScrollArea className="max-h-[60vh] pr-3">
          <div className="space-y-3">
            {!actionable.length && !others.length && (
              <p className="rounded-lg border p-4 text-sm text-muted-foreground">{t('buildActions.nothing')}</p>
            )}
            {actionable.map((issue) => {
              const action = buildActionOf(issue)!
              return (
                <ActionCard
                  key={action}
                  issue={issue}
                  checked={!!picked[action]}
                  onChange={(v) => setPicked((p) => ({ ...p, [action]: v }))}
                  onNavigate={close}
                />
              )
            })}
            {others.length > 0 && (
              <div className="space-y-2 rounded-lg border p-4">
                <p className="text-sm font-medium">{t('buildActions.othersTitle', { count: others.length })}</p>
                <ul className="space-y-2">
                  {others.map((i, k) => {
                    const link = issueLink(t, i)
                    return (
                      <li key={k} className="flex items-start gap-2 text-sm">
                        <CircleAlert className="mt-0.5 size-4 shrink-0 text-destructive" />
                        <div>
                          {link && (
                            <Link to={link.to} onClick={close} className="font-medium underline-offset-4 hover:underline">
                              {link.label}
                            </Link>
                          )}
                          <p className="text-muted-foreground">{issueText(t, i)}</p>
                        </div>
                      </li>
                    )
                  })}
                </ul>
              </div>
            )}
          </div>
        </ScrollArea>
        <DialogFooter className="items-center gap-2 sm:justify-between">
          <p className="text-xs text-muted-foreground">
            {others.length ? t('buildActions.fixOthers') : ready ? t('buildActions.ready') : t('buildActions.pick')}
          </p>
          <div className="flex gap-2">
            <Button variant="outline" onClick={close}>
              {t('common.cancel')}
            </Button>
            <Button disabled={!ready} onClick={() => (close(), onBuild(actions))}>
              <Hammer /> {t('patch.build')}
            </Button>
          </div>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
