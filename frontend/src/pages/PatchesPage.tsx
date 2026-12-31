import { useQuery } from '@tanstack/react-query'
import { BadgeCheck } from 'lucide-react'
import { useState } from 'react'
import { api } from '@/api/client'
import type { EditForm, GamePatch, GamePatchesDetail } from '@/api/types'
import { EditActions, useEntityForm } from '@/components/common/edit'
import { LoadingBlock } from '@/components/layout/LoadingBlock'
import { Badge } from '@/components/ui/badge'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Switch } from '@/components/ui/switch'
import { useI18n, type MessageKey } from '@/i18n'
import { useToken } from '@/state/queries'

/** Every on/off game patch the app knows, in the order shown (keys of GamePatchesDetail.patches). */
const GAME_PATCHES: { id: GamePatch; title: MessageKey; description: MessageKey; note: MessageKey }[] = [
  {
    id: 'custom_scoreboard',
    title: 'patches.customScoreboard.title',
    description: 'patches.customScoreboard.description',
    note: 'patches.customScoreboard.note',
  },
  {
    id: 'close_up_heads',
    title: 'patches.closeUpHeads.title',
    description: 'patches.closeUpHeads.description',
    note: 'patches.closeUpHeads.note',
  },
  {
    id: 'more_substitutions',
    title: 'patches.moreSubstitutions.title',
    description: 'patches.moreSubstitutions.description',
    note: 'patches.moreSubstitutions.note',
  },
  {
    id: 'bigger_bench',
    title: 'patches.biggerBench.title',
    description: 'patches.biggerBench.description',
    note: 'patches.biggerBench.note',
  },
  {
    id: 'background_sound',
    title: 'patches.backgroundSound.title',
    description: 'patches.backgroundSound.description',
    note: 'patches.backgroundSound.note',
  },
  {
    id: 'crash_log',
    title: 'patches.crashLog.title',
    description: 'patches.crashLog.description',
    note: 'patches.crashLog.note',
  },
]

/** Optional changes to the game itself (the Street Studio's Patches page), switched on per project; all off by
 * default. Saved as one screen (Save / Discard / all off) instead of the Street Studio's draft. */
export function PatchesPage() {
  const { t } = useI18n()
  const token = useToken()
  const queryKey = ['patches', token]
  const { data, isLoading, error } = useQuery({ queryKey, queryFn: () => api.gamePatches(), enabled: !!token })
  const [pending, setPending] = useState<Partial<Record<GamePatch, boolean>>>({})
  const changed = Object.entries(pending).filter(([id, on]) => data?.patches[id as GamePatch] !== on)
  // the switches go through the common form for Save / Discard / all off
  const entity = useEntityForm<GamePatchesDetail & EditForm>({
    kind: 'patches',
    data: data ? { ...data, values: {}, saved: {}, fields: [] } : undefined,
    queryKey,
    invalidate: ['patches'],
    save: async () => {
      const saved = await api.saveGamePatches(pending)
      setPending({})
      return { ...saved, values: {}, saved: {}, fields: [] }
    },
    reset: async () => {
      setPending({})
      return { ...(await api.resetGamePatches()), values: {}, saved: {}, fields: [] }
    },
    extraDirty: changed.length > 0,
    onDiscard: () => setPending({}),
  })
  if (isLoading) return <LoadingBlock />
  if (!data) return <p className="text-muted-foreground">{error?.message ?? t('list.empty')}</p>
  const enabled = (id: GamePatch) => pending[id] ?? data.patches[id]
  const toggle = (id: GamePatch, on: boolean) => setPending((p) => ({ ...p, [id]: on }))

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap justify-between gap-x-4 gap-y-3">
        <div>
          <h1 className="text-2xl font-semibold">{t('nav.patches')}</h1>
          <p className="text-sm text-muted-foreground">{t('patches.description')}</p>
        </div>
        <EditActions edited={data.edited} entity={entity} />
      </div>
      {GAME_PATCHES.map((p) => {
        const on = enabled(p.id)
        const switchId = `game-patch-${p.id}`
        return (
          <Card key={p.id}>
            <CardHeader className="flex flex-row items-start justify-between gap-4">
              <div className="space-y-1.5">
                <CardTitle className="flex flex-wrap items-center gap-2">
                  <label htmlFor={switchId} className="cursor-pointer">
                    {t(p.title)}
                  </label>
                  <Badge variant="secondary" className="gap-1 font-normal">
                    <BadgeCheck className="size-3.5" /> {t('patches.validated')}
                  </Badge>
                </CardTitle>
                <CardDescription>{t(p.description)}</CardDescription>
              </div>
              <div className="flex shrink-0 items-center gap-2 pt-0.5">
                <span className="text-sm text-muted-foreground">{t(on ? 'patches.enabled' : 'patches.disabled')}</span>
                <Switch id={switchId} checked={on} onCheckedChange={(v) => toggle(p.id, v)} />
              </div>
            </CardHeader>
            <CardContent>
              <p className="text-xs text-muted-foreground">{t(p.note)}</p>
            </CardContent>
          </Card>
        )
      })}
    </div>
  )
}
