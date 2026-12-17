import { LoaderCircle, Trash2, Undo2, Upload } from 'lucide-react'
import { useRef, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Section } from '@/components/common/detail'
import { LeagueImage } from '@/components/common/pictures'
import { useI18n, type MessageKey } from '@/i18n'
import { toast } from '@/lib/notify'
import { cn } from '@/lib/utils'

/** The league's pictures the game reads (f14mod.fifa14.LEAGUE_PICTURE_SLOTS), each with its version for dark
 * backgrounds: [slot, width, height]. The extractor's league Images tab shows the same grid. */
export const LEAGUE_PICTURES = [
  ['logo', 256, 256],
  ['banner', 512, 128],
  ['small', 256, 256],
  ['tiny', 256, 64],
] as const

export type LeagueSlot = (typeof LEAGUE_PICTURES)[number][0] | `${(typeof LEAGUE_PICTURES)[number][0]}_dark`

/** A picture chosen (with its preview) or removed, not saved yet: Save sends it with the rest of the form. */
export type PendingPicture = { data: string; url: string } | 'remove'
export type PendingPictures = Partial<Record<LeagueSlot, PendingPicture>>

const DARK = '_dark'
const CHECKER = 'bg-[repeating-conic-gradient(var(--muted)_0_25%,transparent_0_50%)] bg-[length:16px_16px]'

/** The slot whose own picture makes this one, as f14mod.leaguepictures.source: itself, its light version or the
 * logo; null = none (the game's file, or a created league's plain tile). */
export function pictureSource(slot: LeagueSlot, own: Set<string>): string | null {
  if (own.has(slot)) return slot
  if (slot.endsWith(DARK)) return pictureSource(slot.slice(0, -DARK.length) as LeagueSlot, own)
  if (slot !== 'logo' && own.has('logo')) return 'logo'
  return null
}

/** Every picture of the league, editable: the light version and the dark one side by side, each on its background
 * (a checkerboard shows the transparency; dark = the dark background the game draws it on). `saved` = the slots
 * with a picture of their own, saved ({slot: saved at}); `pending` = the changes not saved yet. */
export function LeaguePictures({
  id,
  isNew,
  saved,
  game,
  pending,
  onPick,
  onRemove,
  onUndo,
}: {
  id: number
  isNew: boolean
  saved: Record<string, number>
  /** The slots the game has a file for. */
  game: string[]
  pending: PendingPictures
  onPick: (slot: LeagueSlot, file: File) => Promise<void>
  onRemove: (slot: LeagueSlot) => void
  onUndo: (slot: LeagueSlot) => void
}) {
  const { t } = useI18n()
  const own = new Set(Object.keys(saved).filter((s) => pending[s as LeagueSlot] !== 'remove'))
  for (const [s, p] of Object.entries(pending)) if (p && p !== 'remove') own.add(s)
  // the saved pictures: a derived picture changes when any of them does
  const version = Object.values(saved).join('-') || undefined
  return (
    <div className="space-y-4">
      <p className="text-sm text-muted-foreground">{t('leaguePicture.hint')}</p>
      <div className="grid gap-4 lg:grid-cols-2">
        {LEAGUE_PICTURES.flatMap(([kind, width, height]) =>
          [false, true].map((dark) => {
            const slot = (dark ? `${kind}${DARK}` : kind) as LeagueSlot
            const change = pending[slot]
            const source = pictureSource(slot, own)
            const status: MessageKey =
              source === slot
                ? 'leaguePicture.own'
                : source !== null && dark
                  ? 'leaguePicture.fromLight'
                  : source !== null
                    ? 'leaguePicture.fromLogo'
                    : isNew
                      ? 'leaguePicture.tile'
                      : game.includes(slot)
                        ? 'leaguePicture.game'
                        : 'leaguePicture.none'
            // a picture made from one chosen but not saved: its preview (the dark version of the same size), else
            // the saved state until Save
            const sourceChange = source !== null ? pending[source as LeagueSlot] : undefined
            const shown = change && change !== 'remove' ? change : sourceChange && sourceChange !== 'remove' && slot === `${source}${DARK}` ? sourceChange : null
            const afterSave = !shown && source !== null && source !== slot && !!sourceChange
            return (
              <Section
                key={slot}
                title={dark ? `${t(`leaguePicture.${kind}` as MessageKey)} · ${t('leaguePicture.dark')}` : t(`leaguePicture.${kind}` as MessageKey)}
                description={`${width} × ${height}`}
              >
                <div className="space-y-2">
                  <LeagueImageInput
                    dark={dark}
                    preview={
                      shown ? (
                        <img src={shown.url} alt="" className="max-h-full max-w-full object-contain" />
                      ) : source === null && !isNew && !game.includes(slot) ? null : (
                        <LeagueImage id={id} slot={slot} version={version} className="max-h-full max-w-full object-contain" />
                      )
                    }
                    onUpload={(f) => onPick(slot, f)}
                    replace={source === slot}
                  >
                    {change ? (
                      <Button variant="outline" size="sm" onClick={() => onUndo(slot)}>
                        <Undo2 /> {t('leaguePicture.undo')}
                      </Button>
                    ) : (
                      saved[slot] !== undefined && (
                        <Button variant="outline" size="sm" onClick={() => onRemove(slot)}>
                          <Trash2 /> {t('common.remove')}
                        </Button>
                      )
                    )}
                  </LeagueImageInput>
                  <p className="text-xs text-muted-foreground">
                    {t(status)}
                    {afterSave && ` ${t('leaguePicture.afterSave')}`}
                  </p>
                  {change && (
                    <p className="text-xs text-amber-600 dark:text-amber-400">
                      {t(change === 'remove' ? 'leaguePicture.removePending' : 'leaguePicture.pending')}
                    </p>
                  )}
                </div>
              </Section>
            )
          }),
        )}
      </div>
    </div>
  )
}

/** A league picture in a drop zone (the Street Studio's LeagueImageInput): click or drop a file to choose one; a
 * button goes under it (Replace when it is the slot's own picture: `replace`), before the other buttons (`children`). */
function LeagueImageInput({
  dark,
  preview,
  onUpload,
  replace,
  children,
}: {
  dark: boolean
  preview: React.ReactNode
  onUpload: (file: File) => Promise<void>
  replace: boolean
  children?: React.ReactNode
}) {
  const { t } = useI18n()
  const input = useRef<HTMLInputElement>(null)
  const [busy, setBusy] = useState(false)
  const upload = async (f: File) => {
    setBusy(true)
    try {
      await onUpload(f)
    } catch (err) {
      toast.error(err instanceof Error ? err.message : String(err))
    } finally {
      setBusy(false)
    }
  }
  return (
    <>
      <div
        className={cn(
          'flex h-40 cursor-pointer items-center justify-center rounded-lg border border-dashed p-2 transition-colors hover:border-foreground/40',
          dark ? 'bg-neutral-900' : CHECKER,
        )}
        title={t('image.clickOrDrop')}
        onClick={() => !busy && input.current?.click()}
        onDragOver={(e) => e.preventDefault()}
        onDrop={(e) => {
          e.preventDefault()
          const f = e.dataTransfer.files[0]
          if (f && !busy) void upload(f)
        }}
      >
        {busy ? <LoaderCircle className="animate-spin text-muted-foreground" /> : preview}
      </div>
      <input
        ref={input}
        type="file"
        accept="image/png,image/jpeg,image/webp,image/bmp,image/gif"
        className="hidden"
        onChange={(e) => {
          const f = e.target.files?.[0]
          e.target.value = ''
          if (f) void upload(f)
        }}
      />
      <div className="flex justify-end gap-2">
        <Button variant="outline" size="sm" disabled={busy} onClick={() => input.current?.click()}>
          <Upload /> {t(replace ? 'common.replace' : 'leaguePicture.upload')}
        </Button>
        {children}
      </div>
    </>
  )
}
