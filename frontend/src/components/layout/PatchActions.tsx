import { useMutation, useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, ChevronDown, CircleAlert, Download, FolderOpen, Hammer, Loader2, RotateCcw } from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuSeparator, DropdownMenuTrigger } from '@/components/ui/dropdown-menu'
import { ScrollArea } from '@/components/ui/scroll-area'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'
import { api, ApiError } from '@/api/client'
import type { EquipmentKind, Job, ProjectIssue } from '@/api/types'
import { hasMessage, useI18n, type MessageKey } from '@/i18n'
import { BuildActionsDialog, buildBlockers } from '@/components/layout/BuildActions'
import { BuildProgressDialog } from '@/components/layout/BuildProgress'
import { ImportProgressDialog } from '@/components/layout/ImportProgress'
import { InstallProgressDialog } from '@/components/layout/InstallProgress'
import { issueLink, issueText } from '@/lib/issues'
import { toast } from '@/lib/notify'
import { useProjectIssues, useStatus } from '@/state/queries'

/** A generic eye / hair of an imported package that changed code (backend f14mod.genericparts). */
interface GenericNote {
  part: 'eyes' | 'hair'
  from: number
  to: number
  how: 'new' | 'same' | 'full'
}

/** The generic parts of an import that changed code, one line per part: "Olhos novos no projeto (7): 3 → 10
 * (437 jogadores) · 6 → 11 (37)…" (the first player that brings one and the next ones that find it counted
 * together), and the ones replaced by the game's closest (no code left) apart: those are a warning. */
function genericLines(t: ReturnType<typeof useI18n>['t'], notes: GenericNote[]) {
  const groups = new Map<string, { note: GenericNote; count: number }>()
  for (const n of notes) {
    const key = `${n.part}:${n.from}:${n.to}:${n.how === 'full' ? 'full' : 'moved'}`
    const g = groups.get(key)
    if (g) g.count++
    else groups.set(key, { note: n, count: 1 })
  }
  const lines: { text: string; warn: boolean }[] = []
  for (const part of ['eyes', 'hair'] as const) {
    for (const full of [false, true]) {
      const items = [...groups.values()]
        .filter((g) => g.note.part === part && (g.note.how === 'full') === full)
        .sort((a, b) => b.count - a.count)
      if (!items.length) continue
      const list = items.map((g) => t('share.genericItem', { from: g.note.from, to: g.note.to, count: g.count })).join(' · ')
      const key = `share.generic${part === 'eyes' ? 'Eyes' : 'Hair'}${full ? 'Nearest' : 'Moved'}` as MessageKey
      lines.push({ text: t(key, { count: items.length, list }), warn: full })
    }
  }
  return lines
}

export type PatchJobKind = Exclude<Job['kind'], 'import'>

/** Starts a build / install / uninstall job; the status is polled while it runs. A build may carry the build
 * actions the user picked (BuildActionsDialog). */
export function usePatchJob() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (job: PatchJobKind | { kind: 'build'; actions: string[] }) => {
      const kind = typeof job === 'string' ? job : job.kind
      if (kind === 'build') return api.buildPatch(typeof job === 'string' ? [] : job.actions)
      return kind === 'install' ? api.installPatch() : api.uninstallPatch()
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ['status'] }),
    onError: (e: Error) => toast.error(e.message),
  })
}

/** "Gerar patch" like the Street Studio's: a patch already up to date is built again only if the user confirms.
 * With errors, the build dialog opens instead (BuildActionsDialog: the actions that get past some of them, for this
 * build only). Returns the click handler and the dialogs to render. */
export function useBuildPatch() {
  const { t } = useI18n()
  const qc = useQueryClient()
  const status = useStatus().data
  const listed = useProjectIssues()
  const [rebuildOpen, setRebuildOpen] = useState(false)
  const [actionsOpen, setActionsOpen] = useState(false)
  const [checking, setChecking] = useState(false)
  // the issues the build dialog shows: read again on each click (on a big project the list on screen may still be
  // the one from before the last change, and the build would only be refused by the backend)
  const [fresh, setFresh] = useState<ProjectIssue[] | null>(null)
  const start = useMutation({
    mutationFn: (actions: string[]) => api.buildPatch(actions),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['status'] }),
    onError: (e: Error) => {
      // items over a limit of the patch (the list was not up to date): the build dialog, not an error
      if (e instanceof ApiError && e.code === 'patch_limit_over') void openActions((e.detail ?? '').split(/,\s*/))
      else toast.error(e.message)
    },
  })
  /** The issue of a limited kind as the build dialog shows it, made from its screen's list (the same fit the build
   * uses: backend f14api.limits), for a refusal the issues did not have yet. */
  const limitIssue = async (kind: string): Promise<ProjectIssue | null> => {
    try {
      const limit = (await api.equipmentList(kind as EquipmentKind)).limit
      if (!limit || !limit.over.length) return null
      const { kind: _, ...params } = limit
      return {
        code: 'patch_limit_over', severity: 'error', kind: null, id: null, entity: null, field: kind, name: null,
        params: { ...params, total: limit.fits.length + limit.over.length, action: `${kind}:substitute` } as unknown as ProjectIssue['params'],
      }
    } catch {
      return null
    }
  }
  const readIssues = async () => {
    try {
      const found = (await api.issues()).issues
      void qc.invalidateQueries({ queryKey: ['status', 'issues'] })
      return found
    } catch {
      return listed // the backend did not answer: what the screen has
    }
  }
  const openActions = async (refused: string[] = []) => {
    const issues = await readIssues()
    // a kind the build refused that the issues do not show (yet): its issue from its own screen
    const shown = new Set(issues.filter((i) => i.code === 'patch_limit_over').map((i) => i.field))
    const missing = (await Promise.all(refused.filter((k) => k && !shown.has(k)).map(limitIssue))).filter((i) => i !== null)
    setFresh([...missing, ...issues])
    setActionsOpen(true)
  }
  const build = async () => {
    setChecking(true)
    try {
      const issues = await readIssues()
      const blockers = buildBlockers(issues)
      if (blockers.actionable.length || blockers.others.length) {
        setFresh(issues)
        setActionsOpen(true)
      } else if (status?.patch?.up_to_date) setRebuildOpen(true)
      else start.mutate([])
    } finally {
      setChecking(false)
    }
  }
  const confirm = (
    <>
    <BuildActionsDialog
      open={actionsOpen}
      onOpenChange={setActionsOpen}
      issues={fresh ?? listed}
      onBuild={(actions) => start.mutate(actions)}
    />
    <AlertDialog open={rebuildOpen} onOpenChange={setRebuildOpen}>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>{t('patch.rebuildTitle')}</AlertDialogTitle>
          <AlertDialogDescription>{t('patch.rebuildDescription')}</AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel>{t('common.cancel')}</AlertDialogCancel>
          <AlertDialogAction onClick={() => start.mutate([])}>{t('patch.rebuild')}</AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
    </>
  )
  return { build: () => void build(), confirm, pending: start.isPending || checking }
}

/** "1 min 5 s" / "12 s" (the Street Studio's build time). */
function duration(t: ReturnType<typeof useI18n>['t'], total: number) {
  const seconds = Math.round(total)
  return seconds < 60
    ? t('patch.durationSeconds', { seconds })
    : t('patch.durationMinutes', { minutes: Math.floor(seconds / 60), seconds: seconds % 60 })
}

// the menu name of each kind an import brings (nav.<name> in the dictionaries)
const IMPORT_NAV: Record<string, string> = {
  country: 'countries', league: 'leagues', team: 'teams', player: 'players', stadium: 'stadiums',
  adboard: 'adboards', formation: 'formations', boot: 'boots', glove: 'gloves', ball: 'balls', numberfont: 'numberfonts', namefont: 'namefonts',
}

/** Tells the user when a job ends, whatever screen is open (mounted once, in the shell), and shows the build's
 * progress while it runs. */
export function JobWatcher() {
  const { t } = useI18n()
  const qc = useQueryClient()
  const job = useStatus().data?.job
  const last = useRef<string | null>(null)
  useEffect(() => {
    if (!job) return
    const key = `${job.id}:${job.state}`
    if (last.current === key) return
    const first = last.current === null
    last.current = key
    if (job.state === 'running' || first) return // still running, or ended before the app opened
    if (job.kind === 'import') {
      const r = job.result as { count?: number; imported?: Record<string, number[]>; generic?: GenericNote[] } | null
      if (job.state === 'done') {
        const what = Object.entries(r?.imported ?? {})
          .map(([k, ids]) => `${t(`nav.${IMPORT_NAV[k] ?? k}` as MessageKey)}: ${ids.length}`)
          .join(' · ')
        const changed = genericLines(t, r?.generic ?? [])
        // a part replaced by the game's closest is a warning; new codes are what the import is meant to do
        const notify = changed.some((l) => l.warn) ? toast.warning : toast.success
        // title = the total; description = what came in per kind and what changed (the whole text stays in the
        // notification center, so the toast closes by itself like the others)
        const lines = [...(what ? [what] : []), ...changed.map((l) => l.text)]
        notify(t('share.imported', { count: r?.count ?? 0 }), {
          description: lines.length ? (
            <span className="block space-y-1">
              {lines.map((line) => (
                <span key={line} className="block">
                  {line}
                </span>
              ))}
            </span>
          ) : undefined,
          keep: true,
        })
      } else if (job.code === 'import_cancelled') toast.info(t('import.stopped'), { keep: true })
      else toast.error(t('import.failed', { detail: job.error ?? '' }))
      void qc.invalidateQueries()
      return
    }
    if (job.state === 'done' && job.kind === 'build') {
      const r = (job.result ?? {}) as { files?: number; cache_reused_files?: number; duration_s?: number }
      const count = r.files ?? 0
      const reused = Math.min(r.cache_reused_files ?? 0, count)
      toast.success(t('patch.built'), {
        description: t('patch.builtDetail', { count, made: count - reused, reused, time: duration(t, r.duration_s ?? 0) }),
        keep: true,
      })
    } else if (job.state === 'done' && job.kind === 'install') {
      const r = (job.result ?? {}) as { copied?: number; kept?: number; restored?: number }
      toast.success(t('patch.done.install'), {
        description: t('patch.installedDetail', { copied: r.copied ?? 0, kept: r.kept ?? 0, restored: r.restored ?? 0 }),
        keep: true,
      })
    } else if (job.state === 'done') toast.success(t(`patch.done.${job.kind}` as MessageKey), { keep: true })
    else if (job.code === 'build_cancelled') {
      // stopped by the user: what was made is in the build cache, building again continues from there
      toast.info(t('patch.buildStopped'), {
        description: t('patch.buildStoppedDetail'),
        keep: true,
        duration: 10000,
        action: {
          label: t('patch.buildContinue'),
          onClick: () =>
            void api
              .buildPatch()
              .then(() => qc.invalidateQueries({ queryKey: ['status'] }))
              .catch((e: Error) => toast.error(e.message)),
        },
      })
    } else if (job.code && hasMessage(`buildError.${job.code}`)) toast.error(t(`buildError.${job.code}` as MessageKey, { detail: job.detail ?? '' }))
    else toast.error(job.error ?? t('patch.failed'))
    void qc.invalidateQueries()
  }, [job, qc, t])
  return (
    <>
      <BuildProgressDialog open={job?.kind === 'build' && job.state === 'running'} />
      <ImportProgressDialog open={job?.kind === 'import' && job.state === 'running'} />
      <InstallProgressDialog action="install" open={job?.kind === 'install' && job.state === 'running'} />
      <InstallProgressDialog action="uninstall" open={job?.kind === 'uninstall' && job.state === 'running'} />
    </>
  )
}

/** The issues, errors first, each with a link to its league/team/player. */
function IssueList({ issues, onNavigate }: { issues: ProjectIssue[]; onNavigate: () => void }) {
  const { t } = useI18n()
  const sorted = useMemo(() => [...issues].sort((a, b) => (a.severity === b.severity ? 0 : a.severity === 'error' ? -1 : 1)), [issues])
  if (sorted.length === 0) return <p className="text-sm text-muted-foreground">{t('issues.none')}</p>
  return (
    <ul className="space-y-2">
      {sorted.map((i, k) => {
        const link = issueLink(t, i)
        return (
          <li key={k} className="flex items-start gap-2 text-sm">
            {i.severity === 'error' ? (
              <CircleAlert className="mt-0.5 size-4 shrink-0 text-destructive" />
            ) : (
              <AlertTriangle className="mt-0.5 size-4 shrink-0 text-amber-600" />
            )}
            <div>
              {link && (
                <Link to={link.to} className="font-medium underline-offset-4 hover:underline" onClick={onNavigate}>
                  {link.label}
                </Link>
              )}
              <p className="text-muted-foreground">{issueText(t, i)}</p>
            </div>
          </li>
        )
      })}
    </ul>
  )
}

function IssuesDialog({ open, onOpenChange, issues }: { open: boolean; onOpenChange: (v: boolean) => void; issues: ProjectIssue[] }) {
  const { t } = useI18n()
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent width="lg">
        <DialogHeader>
          <DialogTitle>{t('issues.title')}</DialogTitle>
          <DialogDescription>{t('issues.description')}</DialogDescription>
        </DialogHeader>
        <ScrollArea className="max-h-[60vh] pr-3">
          <IssueList issues={issues} onNavigate={() => onOpenChange(false)} />
        </ScrollArea>
      </DialogContent>
    </Dialog>
  )
}

/** Header actions: build the patch (the main action), install it, and the rest in a menu (uninstall last). */
export function PatchActions() {
  const { t } = useI18n()
  const status = useStatus().data
  const start = usePatchJob()
  const rebuild = useBuildPatch()
  const issues = useProjectIssues()
  const [issuesOpen, setIssuesOpen] = useState(false)
  if (status?.game.state !== 'ready') return null
  const errors = issues.filter((i) => i.severity === 'error').length
  const warnings = issues.length - errors
  const job = status.job
  const running = job?.state === 'running' || start.isPending || rebuild.pending
  const busy = (kind: PatchJobKind) => job?.state === 'running' && job.kind === kind
  const patch = status.patch
  const canInstall = !!patch?.up_to_date
  const patchBadge = !patch?.built ? (
    <Badge variant="outline">{t('patch.badgeNeverBuilt')}</Badge>
  ) : patch.up_to_date ? (
    <Badge variant="secondary">{t('patch.badgeUpToDate')}</Badge>
  ) : (
    <Badge variant="outline" className="border-amber-500 text-amber-700 dark:text-amber-400">
      {t('patch.badgeNotBuilt')}
    </Badge>
  )
  return (
    <div className="flex items-center gap-2">
      {patchBadge}
      <Button variant="ghost" size="sm" onClick={() => setIssuesOpen(true)}>
        <CircleAlert className={errors ? 'text-destructive' : 'text-muted-foreground'} /> {errors}
        <AlertTriangle className={warnings ? 'text-amber-600' : 'text-muted-foreground'} /> {warnings}
      </Button>
      <Tooltip>
        <TooltipTrigger asChild>
          <span>
            <Button size="sm" disabled={running} onClick={rebuild.build}>
              {busy('build') ? <Loader2 className="animate-spin" /> : <Hammer />} {t('patch.build')}
            </Button>
          </span>
        </TooltipTrigger>
        <TooltipContent>{errors > 0 ? t('buildActions.buttonHint') : t('patch.buildHint')}</TooltipContent>
      </Tooltip>
      <Tooltip>
        <TooltipTrigger asChild>
          <span>
            <Button variant="outline" size="sm" disabled={running || !canInstall} onClick={() => start.mutate('install')}>
              {busy('install') ? <Loader2 className="animate-spin" /> : <Download />} {t('patch.install')}
            </Button>
          </span>
        </TooltipTrigger>
        {!canInstall && <TooltipContent>{t('patch.buildBeforeInstall')}</TooltipContent>}
      </Tooltip>
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <Button variant="outline" size="icon-sm" aria-label={t('patch.more')} title={t('patch.more')}>
            <ChevronDown />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end">
          <DropdownMenuItem disabled={!status.patch_built} onSelect={() => void api.openPatchFolder()}>
            <FolderOpen /> {t('patch.openFolder')}
          </DropdownMenuItem>
          <DropdownMenuSeparator />
          <DropdownMenuItem variant="destructive" disabled={running || status.game.check?.state !== 'patched'} onSelect={() => start.mutate('uninstall')}>
            {busy('uninstall') ? <Loader2 className="animate-spin" /> : <RotateCcw />} {t('patch.uninstall')}
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
      <IssuesDialog open={issuesOpen} onOpenChange={setIssuesOpen} issues={issues} />
      {rebuild.confirm}
    </div>
  )
}
