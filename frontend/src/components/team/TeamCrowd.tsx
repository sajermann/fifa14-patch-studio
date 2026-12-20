import { useMutation } from '@tanstack/react-query'
import { Loader2, Trash2, Upload } from 'lucide-react'
import { useRef } from 'react'
import { CROWD_FLAG_SLOTS, type CrowdSlot, type FieldValue, type TeamDetail } from '@/api/types'
import { Section } from '@/components/common/detail'
import { CrowdPicture, readPicture, ZoomDialog } from '@/components/common/pictures'
import { Button } from '@/components/ui/button'
import { useI18n } from '@/i18n'
import { toast } from '@/lib/notify'
import { cn } from '@/lib/utils'
import { hex, type PendingPicture } from './pending'

export type PendingCrowd = Partial<Record<CrowdSlot, PendingPicture>>

/** The team's crowd (backend f14mod.crowd): the 4 big flags its fans wave and the big banner of the stands. Each one is
 * the user's picture, else the game's (the team's own, or its model's for a copy), else (made from scratch or
 * imported without them) a flag drawn from the crest and the colors / the game's generic banner. Under each picture,
 * like the crest tab: Upload when there is nothing to replace, else Replace (and Remove for a picture of the user's). */
export function TeamCrowd({
  team,
  pending,
  setPending,
  fields,
}: {
  team: TeamDetail
  pending: PendingCrowd
  setPending: (slot: CrowdSlot, p: PendingPicture) => void
  /** the edited fields: the colors not saved yet redraw the drawn flags */
  fields: Record<string, FieldValue>
}) {
  const { t } = useI18n()
  const color = (column: string) => {
    const v = Array.isArray(fields[column]) ? fields[column] : team.values[column]
    return Array.isArray(v) && v.every((c) => typeof c === 'number') ? hex(v as number[]) : null
  }
  const c1 = color('teamcolor1')
  const c2 = color('teamcolor2')
  const colors: [string, string] | undefined = c1 && c2 ? [c1, c2] : undefined
  return (
    <div className="grid items-start gap-4 lg:grid-cols-2">
      <Section title={t('crowd.flags')} description={t('crowd.flagsHint')}>
        <div className="grid grid-cols-2 gap-4">
          {CROWD_FLAG_SLOTS.map((slot, i) => (
            <CrowdBox
              key={slot}
              team={team}
              slot={slot}
              label={t('crowd.flagN', { n: i + 1 })}
              aspect="aspect-square"
              pending={pending[slot] ?? null}
              setPending={(p) => setPending(slot, p)}
              colors={colors}
              fromGame={team.crowd.game_flags}
            />
          ))}
        </div>
      </Section>
      <Section title={t('crowd.banner')} description={t('crowd.bannerHint')}>
        <CrowdBox
          team={team}
          slot="crowd_banner"
          label={t('crowd.banner')}
          aspect="aspect-[2/1]"
          pending={pending.crowd_banner ?? null}
          setPending={(p) => setPending('crowd_banner', p)}
          fromGame={team.crowd.game_banner}
        />
      </Section>
    </div>
  )
}

/** One crowd picture with zoom, a drop zone and the crest tab's Upload / Replace and Remove buttons. */
function CrowdBox({
  team,
  slot,
  label,
  aspect,
  pending,
  setPending,
  colors,
  fromGame,
}: {
  team: TeamDetail
  slot: CrowdSlot
  label: string
  aspect: string
  pending: PendingPicture
  setPending: (p: PendingPicture) => void
  colors?: [string, string]
  fromGame: boolean
}) {
  const { t } = useI18n()
  const input = useRef<HTMLInputElement>(null)
  const choose = useMutation({
    mutationFn: async (file: File) => ({ data: await readPicture(file), url: URL.createObjectURL(file) }),
    onSuccess: (p) => setPending(p),
    onError: (e: Error) => toast.error(e.message),
  })
  const saved = team.crowd.own[slot] ?? null
  const hasOwn = pending === 'remove' ? false : !!pending || !!saved
  const banner = slot === 'crowd_banner'
  const drawn = !banner && !fromGame && team.crowd.drawn
  // what shows without a picture of the user's: the game's file, a drawn flag, or nothing (the generic banner)
  const shown = hasOwn || fromGame || drawn
  const status = hasOwn ? 'crowd.own' : fromGame ? 'crowd.game' : drawn ? 'crowd.drawn' : banner ? 'crowd.genericBanner' : 'crowd.none'
  return (
    <div className="space-y-2">
      <p className="text-sm font-medium">{label}</p>
      <div
        className={cn(
          'flex items-center justify-center overflow-hidden rounded-lg border border-dashed bg-[repeating-conic-gradient(var(--muted)_0_25%,transparent_0_50%)] bg-[length:16px_16px]',
          aspect,
        )}
        onDragOver={(e) => e.preventDefault()}
        onDrop={(e) => {
          e.preventDefault()
          const f = e.dataTransfer.files[0]
          if (f) choose.mutate(f)
        }}
      >
        {choose.isPending ? (
          <Loader2 className="animate-spin" />
        ) : pending && pending !== 'remove' ? (
          <ZoomDialog
            src={pending.url}
            alt={label}
            trigger={<img src={pending.url} alt="" className="size-full object-contain" />}
            triggerClassName="size-full"
          />
        ) : shown ? (
          <CrowdPicture
            id={team.id}
            slot={slot}
            size={banner ? 1024 : 256}
            version={pending === 'remove' ? null : saved}
            gameOnly={pending === 'remove'}
            colors={drawn ? colors : undefined}
            alt={label}
            zoom
            className="size-full"
          />
        ) : (
          <button
            type="button"
            className="flex size-full cursor-pointer flex-col items-center justify-center gap-2 rounded-lg p-2 text-center text-sm text-muted-foreground"
            onClick={() => input.current?.click()}
          >
            <Upload /> {t('image.clickOrDrop')}
          </button>
        )}
      </div>
      <input
        ref={input}
        type="file"
        accept="image/png,image/jpeg,image/webp,image/bmp,image/gif"
        className="hidden"
        onChange={(e) => {
          const file = e.target.files?.[0]
          if (file) choose.mutate(file)
          e.target.value = ''
        }}
      />
      <p className="text-xs text-muted-foreground">{t(status)}</p>
      {pending && <p className="text-xs text-amber-600 dark:text-amber-400">{t(pending === 'remove' ? 'crowd.removePending' : 'crowd.pending')}</p>}
      <div className="flex flex-wrap justify-end gap-2">
        <Button variant="outline" size="sm" disabled={choose.isPending} onClick={() => input.current?.click()}>
          <Upload /> {t(shown ? 'common.replace' : 'crowd.upload')}
        </Button>
        {hasOwn && (
          <Button variant="outline" size="sm" onClick={() => setPending(saved ? 'remove' : null)}>
            <Trash2 /> {t('common.remove')}
          </Button>
        )}
      </div>
    </div>
  )
}
