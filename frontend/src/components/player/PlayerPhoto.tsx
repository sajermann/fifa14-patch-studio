import { useMutation } from '@tanstack/react-query'
import { Loader2, Trash2, Upload } from 'lucide-react'
import { useRef } from 'react'
import type { PlayerDetail } from '@/api/types'
import { Section } from '@/components/common/detail'
import { Photo, readPicture, ZoomDialog } from '@/components/common/pictures'
import { Button } from '@/components/ui/button'
import { useI18n } from '@/i18n'
import { toast } from '@/lib/notify'
import { cn } from '@/lib/utils'

/** A photo chosen on the screen and not saved yet: a picture (base64 + a local URL), the photo a pack ships with a
 * face, or the user's photo removed. */
export type PendingPhoto = { data: string; url: string } | { pack: string; face: number; url: string } | 'remove' | null

export function PlayerPhotoPreview({ player, pending, className, triggerClassName }: { player: PlayerDetail; pending: PendingPhoto; className: string; triggerClassName?: string }) {
  if (pending && pending !== 'remove') {
    return (
      <ZoomDialog
        src={pending.url}
        alt={player.name}
        trigger={<img src={pending.url} alt="" className={cn('object-contain', className)} />}
        triggerClassName={triggerClassName}
      />
    )
  }
  return (
    <Photo
      id={player.id}
      size={256}
      available={pending !== 'remove' && player.has_photo}
      version={player.own_photo}
      alt={player.name}
      className={className}
      triggerClassName={triggerClassName}
      zoom
    />
  )
}

/** The player's photo (heads/p<id>.dds, 128×128 in the game): the user's picture or the game's. Laid out like the
 * Street Studio's photo card: a checkered preview and drop area with replace and remove below it. */
export function PlayerPhoto({ player, pending, setPending }: { player: PlayerDetail; pending: PendingPhoto; setPending: (p: PendingPhoto) => void }) {
  const { t } = useI18n()
  const input = useRef<HTMLInputElement>(null)
  const choose = useMutation({
    mutationFn: async (file: File) => ({ data: await readPicture(file), url: URL.createObjectURL(file) }),
    onSuccess: (p) => setPending(p),
    onError: (e: Error) => toast.error(e.message),
  })
  const hasOwn = pending !== 'remove' && (!!pending || !!player.own_photo)
  const hasPhoto = pending !== 'remove' && (player.has_photo || hasOwn)
  return (
    <Section title={t('photo.title')} description={t('photo.description')}>
      <div className="space-y-3">
        <div
          className="mx-auto flex size-40 items-center justify-center rounded-lg border border-dashed bg-[repeating-conic-gradient(var(--muted)_0_25%,transparent_0_50%)] bg-[length:16px_16px]"
          onDragOver={(e) => e.preventDefault()}
          onDrop={(e) => {
            e.preventDefault()
            const f = e.dataTransfer.files[0]
            if (f) choose.mutate(f)
          }}
        >
          {choose.isPending ? (
            <Loader2 className="animate-spin" />
          ) : hasPhoto ? (
            <PlayerPhotoPreview player={player} pending={pending} className="size-full rounded-lg" triggerClassName="size-full rounded-lg" />
          ) : (
            <button
              type="button"
              className="flex size-full cursor-pointer flex-col items-center justify-center gap-2 rounded-lg p-2 text-center text-xs text-muted-foreground focus-visible:outline-2 focus-visible:outline-ring"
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
        {pending && <p className="text-center text-xs text-amber-600 dark:text-amber-400">{t(pending !== 'remove' && 'pack' in pending ? 'photo.fromPackPending' : 'photo.pending')}</p>}
        {hasPhoto && (
          <div className="flex justify-center gap-2">
            <Button variant="outline" size="sm" disabled={choose.isPending} onClick={() => input.current?.click()}>
              <Upload /> {t('common.replace')}
            </Button>
            {hasOwn && (
              <Button variant="outline" size="sm" onClick={() => setPending(player.own_photo ? 'remove' : null)}>
                <Trash2 /> {t('common.remove')}
              </Button>
            )}
          </div>
        )}
      </div>
    </Section>
  )
}
