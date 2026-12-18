import { useMutation } from '@tanstack/react-query'
import { Loader2, Trash2, Upload } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { ApiError, api, chantAudioUrl } from '@/api/client'
import type { TeamDetail } from '@/api/types'
import { Section } from '@/components/common/detail'
import { readPicture } from '@/components/common/pictures'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { hasMessage, useI18n, type MessageKey } from '@/i18n'
import { toast } from '@/lib/notify'
import { cn } from '@/lib/utils'
import { useToken } from '@/state/queries'

/** The moments of a match a team's chant can play in (the game's sample groups, backend f14mod.chants.GROUPS). */
export const CHANT_GROUPS = ['CLUB_ANTHEM', 'EXPECTING_WIN', 'MOTIVATIONAL_HIGH', 'MOTIVATIONAL_LOW', 'TEAM_HIGH', 'TEAM_LOW', 'TEAM_GOAL'] as const
/** The sound files the backend converts (an .sps is the game's own format). */
const ACCEPTED = '.sps,.mp3,.wav,.ogg,.flac,.m4a,.opus'

/** A chant uploaded and not saved yet: the recording (base64 SPS), its name, the decoded sound to play (null = no
 * player) and its moments. */
export interface NewChant {
  key: string
  data: string
  name: string
  url: string | null
  groups: string[]
}

/** The chants changed on the page, not saved yet: Save sends them with the rest (groups: the new moments of a saved
 * chant, by its id). */
export interface PendingChants {
  add: NewChant[]
  remove: string[]
  groups: Record<string, string[]>
}

export const NO_PENDING_CHANTS: PendingChants = { add: [], remove: [], groups: {} }
export const hasPendingChants = (p: PendingChants) => p.add.length > 0 || p.remove.length > 0 || Object.keys(p.groups).length > 0

const sameGroups = (a: string[], b: string[]) => a.length === b.length && a.every((g) => b.includes(g))
const toggled = (groups: string[], group: string) =>
  CHANT_GROUPS.filter((g) => (g === group ? !groups.includes(g) : groups.includes(g)))

function blobBase64(blob: Blob): Promise<string> {
  return readPicture(new File([blob], 'chant.sps'))
}

/** The team's crowd chants (backend f14mod.chants), the extractor's list of them with Upload and Remove: recordings
 * that a package brought or the user uploaded (any sound the backend converts into the game's format), each one with
 * the browser's player and the moments of the match it plays in. The patch puts the ones with a moment into the
 * game. */
export function TeamChants({
  team,
  pending,
  setPending,
}: {
  team: TeamDetail
  pending: PendingChants
  setPending: (p: PendingChants) => void
}) {
  const { t } = useI18n()
  const token = useToken()
  const input = useRef<HTMLInputElement>(null)
  const { items, playable } = team.chants
  const choose = useMutation({
    mutationFn: async (file: File): Promise<NewChant> => {
      const data = await blobBase64(await api.chantConvert(await readPicture(file), file.name))
      let url: string | null = null
      try {
        url = URL.createObjectURL(await api.chantPreview(data))
      } catch (e) {
        // the file is checked before it is decoded: only a machine without the decoder keeps it without a player
        if (!(e instanceof ApiError) || e.code !== 'chant_decoder_missing') throw e
      }
      return { key: `${Date.now()}-${file.name}`, data, name: file.name.replace(/\.[^.]*$/, ''), url, groups: [...CHANT_GROUPS] }
    },
    onSuccess: (chant) => setPending({ ...pending, add: [...pending.add, chant] }),
    onError: (e: Error) => toast.error(e.message),
  })
  const label = (name: string | null, code: number | null) => name ?? t('chants.unnamed', { code: code ?? '?' })
  const empty = items.length === 0 && pending.add.length === 0
  return (
    <Section
      title={t('chants.title')}
      description={t('chants.hint')}
      className="lg:col-span-2"
      action={
        <Button variant="outline" size="sm" disabled={choose.isPending} onClick={() => input.current?.click()}>
          {choose.isPending ? <Loader2 className="animate-spin" /> : <Upload />} {t('chants.upload')}
        </Button>
      }
    >
      <input
        ref={input}
        type="file"
        accept={ACCEPTED}
        className="hidden"
        onChange={(e) => {
          const file = e.target.files?.[0]
          if (file) choose.mutate(file)
          e.target.value = ''
        }}
      />
      {empty ? (
        <p className="text-sm text-muted-foreground">{t('chants.none')}</p>
      ) : (
        <>
          {!playable && <p className="mb-3 text-sm text-muted-foreground">{t('chants.noDecoder')}</p>}
          <ul className="divide-y rounded-lg border">
            {items.map((chant) => {
              const name = label(chant.name, chant.sample_id)
              const removed = pending.remove.includes(chant.id)
              const groups = pending.groups[chant.id] ?? chant.groups
              const setGroups = (next: string[]) => {
                const { [chant.id]: _old, ...rest } = pending.groups
                setPending({ ...pending, groups: sameGroups(next, chant.groups) ? rest : { ...rest, [chant.id]: next } })
              }
              return (
                <ChantRow
                  key={chant.id}
                  name={name}
                  groups={groups}
                  onToggle={removed ? undefined : (g) => setGroups(toggled(groups, g))}
                  src={playable ? chantAudioUrl(team.id, chant.id, token) : null}
                  status={removed ? t('chants.removePending') : chant.id in pending.groups ? t('chants.groupsPending') : null}
                  dimmed={removed}
                  onRemove={removed ? undefined : () => setPending({ ...pending, remove: [...pending.remove, chant.id] })}
                />
              )
            })}
            {pending.add.map((chant) => (
              <ChantRow
                key={chant.key}
                name={chant.name}
                groups={chant.groups}
                onToggle={(g) => setPending({ ...pending, add: pending.add.map((c) => (c === chant ? { ...c, groups: toggled(c.groups, g) } : c)) })}
                src={chant.url}
                status={t('chants.pending')}
                onRemove={() => setPending({ ...pending, add: pending.add.filter((c) => c.key !== chant.key) })}
              />
            ))}
          </ul>
        </>
      )}
    </Section>
  )
}

function ChantRow({
  name,
  groups,
  onToggle,
  src,
  status,
  dimmed,
  onRemove,
}: {
  name: string
  groups: string[]
  onToggle?: (group: string) => void
  src: string | null
  status: string | null
  dimmed?: boolean
  onRemove?: () => void
}) {
  const { t } = useI18n()
  const label = (group: string) => {
    const key = `chants.group.${group}`
    return hasMessage(key) ? t(key as MessageKey) : group
  }
  return (
    <li className="grid items-center gap-x-4 gap-y-2 p-3 sm:grid-cols-[minmax(0,1fr)_minmax(12rem,20rem)_auto]">
      <div className={cn('min-w-0', dimmed && 'opacity-50')}>
        <p className={cn('break-words text-sm font-medium', dimmed && 'line-through')}>{name}</p>
        {status && <p className="text-xs text-amber-600 dark:text-amber-400">{status}</p>}
      </div>
      <div>{src && !dimmed && <ChantPlayer src={src} name={name} />}</div>
      <div className="flex justify-end">
        {onRemove && (
          <Button variant="outline" size="sm" onClick={onRemove}>
            <Trash2 /> {t('common.remove')}
          </Button>
        )}
      </div>
      {!dimmed && (
        <div className="space-y-1.5 sm:col-span-3">
          <div role="group" aria-label={t('chants.groups')} className="flex flex-wrap gap-1.5">
            {CHANT_GROUPS.map((group) => {
              const on = groups.includes(group)
              return (
                <Badge key={group} asChild variant={on ? 'default' : 'outline'}>
                  <button type="button" aria-pressed={on} disabled={!onToggle} onClick={() => onToggle?.(group)}
                    className={cn('h-6 cursor-pointer px-2.5', !on && 'text-muted-foreground hover:bg-muted', !onToggle && 'cursor-default')}>
                    {label(group)}
                  </button>
                </Badge>
              )
            })}
          </div>
          {groups.length === 0 && <p className="text-xs text-muted-foreground">{t('chants.noGroups')}</p>}
        </div>
      )}
    </li>
  )
}

/** The browser's audio controls (the extractor's ChantPlayer). */
function ChantPlayer({ src, name }: { src: string; name: string }) {
  const { t } = useI18n()
  const [failed, setFailed] = useState(false)
  useEffect(() => setFailed(false), [src])
  return (
    <>
      <audio controls preload="none" src={src} aria-label={t('chants.play', { name })}
        onError={() => setFailed(true)} onCanPlay={() => setFailed(false)} className="h-9 w-full" />
      {failed && <p role="status" className="mt-1 text-xs text-destructive">{t('chants.playFailed')}</p>}
    </>
  )
}
