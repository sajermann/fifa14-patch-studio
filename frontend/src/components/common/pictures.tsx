import { Flag, ImageOff, Shield, Trophy, User } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { Dialog, DialogContent, DialogTitle, DialogTrigger } from '@/components/ui/dialog'
import { useI18n } from '@/i18n'
import { useToken } from '@/state/queries'
import { cn } from '@/lib/utils'

/** The URL of the same picture at its full size (no `size`), for the zoom. */
function fullSize(url: string) {
  const [path, query = ''] = url.split('?')
  const q = new URLSearchParams(query)
  q.delete('size')
  const rest = q.toString()
  return rest ? `${path}?${rest}` : path
}

/** Picture of the loaded game (the URL carries the game's token); a missing or broken file shows `fallback`. With
 * `zoom`, a click opens it big in a dialog (the extractor's zoom; off by default here: many pictures sit in buttons). */
function GameImage({ url, alt, className, fallback, available = true, zoom = false, triggerClassName }: { url: string; alt: string; className?: string; fallback: React.ReactNode; available?: boolean; zoom?: boolean; triggerClassName?: string }) {
  const token = useToken()
  const [failed, setFailed] = useState<string | null>(null)
  const src = `${url}${url.includes('?') ? '&' : '?'}v=${token}`
  if (!available || failed === src) return <span className={cn('inline-flex items-center justify-center text-muted-foreground/50', className)}>{fallback}</span>
  const image = <img src={src} alt={alt} loading="lazy" className={cn('object-contain', className)} onError={() => setFailed(src)} />
  if (!zoom) return image
  const big = fullSize(url)
  return <ZoomDialog src={`${big}${big.includes('?') ? '&' : '?'}v=${token}`} alt={alt} trigger={image} triggerClassName={triggerClassName} />
}

/** A picture big in a dialog (the extractor's zoom). */
export function ZoomDialog({ open, onOpenChange, src, alt, trigger, triggerClassName }: { open?: boolean; onOpenChange?: (open: boolean) => void; src: string; alt: string; trigger?: ReactNode; triggerClassName?: string }) {
  const { t } = useI18n()
  const label = alt ? `${t('image.zoom')}: ${alt}` : t('image.zoom')
  return (
    <span className="contents" onClick={(e) => e.stopPropagation()}>
      <Dialog open={open} onOpenChange={onOpenChange}>
        {trigger && (
          <DialogTrigger
            type="button"
            className={cn('inline-flex max-w-full shrink-0 cursor-zoom-in rounded-sm focus-visible:outline-2 focus-visible:outline-ring [&>img]:pointer-events-none', triggerClassName)}
            aria-label={label}
            title={label}
          >
            {trigger}
          </DialogTrigger>
        )}
        <DialogContent width="picture" aria-describedby={undefined}>
          <DialogTitle className="sr-only">{alt || t('image.zoom')}</DialogTitle>
          <div className="flex max-h-[80vh] items-center justify-center overflow-auto rounded bg-[repeating-conic-gradient(#8881_0_25%,transparent_0_50%)] bg-[length:16px_16px]">
            {open !== false && <img src={src} alt={alt} className="h-[70vh] w-full object-contain" />}
          </div>
        </DialogContent>
      </Dialog>
    </span>
  )
}

/** A team's crest (`version` = when the user's picture was saved, so a new one is fetched). */
/** A team's crest (`plain` = a copied team's choice not saved yet: true = the plain crest, false = the copied one). */
export function Crest({ id, size = 64, className, available, version, plain, zoom, alt = '' }: { id: number; size?: number; className?: string; available?: boolean; version?: number | null; plain?: boolean; zoom?: boolean; alt?: string }) {
  return (
    <GameImage
      url={`/api/image/crest/${id}?size=${size}${version ? `&own=${version}` : ''}${plain === undefined ? '' : `&plain=${plain}`}`}
      alt={alt}
      className={className}
      available={available}
      zoom={zoom}
      fallback={<Shield className="size-1/2" />}
    />
  )
}

/** A picture of the team's crowd (`slot`: crowd_flag0-3 or crowd_banner): the user's, the game's, or a drawn flag
 * (`colors` = the team's two colors not saved yet; `gameOnly` = what shows without the user's picture). */
export function CrowdPicture({ id, slot, size = 256, className, version, colors, gameOnly, zoom, alt = '' }: { id: number; slot: string; size?: number; className?: string; version?: number | null; colors?: [string, string]; gameOnly?: boolean; zoom?: boolean; alt?: string }) {
  const params = [`size=${size}`, version ? `own=${version}` : '', colors ? `c1=${colors[0]}&c2=${colors[1]}` : '', gameOnly ? 'game_only=true' : ''].filter(Boolean).join('&')
  return <GameImage url={`/api/image/crowd/${id}/${slot}?${params}`} alt={alt} className={className} zoom={zoom} triggerClassName="size-full" fallback={<ImageOff className="size-1/3" />} />
}

export function Photo({ id, size = 64, className, available, version, zoom, alt = '', triggerClassName }: { id: number; size?: number; className?: string; available?: boolean; version?: number | null; zoom?: boolean; alt?: string; triggerClassName?: string }) {
  return (
    <GameImage
      url={`/api/image/photo/${id}?size=${size}${version != null ? `&own=${version}` : ''}`}
      alt={alt}
      className={className}
      available={available}
      zoom={zoom}
      triggerClassName={triggerClassName}
      fallback={<User className="size-1/2" />}
    />
  )
}

/** One of a league's pictures (`slot`: the logo by default; f14mod.leaguepictures), as it goes to the game (`version` =
 * when the user's pictures were saved, so a new one is fetched; `gameOnly` = the game's picture even when the user has
 * one). */
export function LeagueImage({ id, size, className, available, version, gameOnly, slot, zoom, alt = '' }: { id: number; size?: number; className?: string; available?: boolean; version?: number | string | null; gameOnly?: boolean; slot?: string; zoom?: boolean; alt?: string }) {
  const params = [size ? `size=${size}` : '', version ? `own=${version}` : '', gameOnly ? 'game_only=true' : '', slot && slot !== 'logo' ? `slot=${slot}` : ''].filter(Boolean).join('&')
  return <GameImage url={`/api/image/league/${id}${params ? `?${params}` : ''}`} alt={alt} className={className} available={available} zoom={zoom} fallback={<ImageOff className="size-1/2" />} />
}

/** A tournament's trophy (`version` = when the user's picture was saved, so a new one is fetched; `gameOnly` = the game's
 * trophy with this number). */
export function TrophyImage({ id, size = 64, className, version, gameOnly }: { id: number; size?: number; className?: string; version?: string | number | null; gameOnly?: boolean }) {
  const url = `/api/image/trophy/${id}?size=${size}${version ? `&own=${version}` : ''}${gameOnly ? '&game_only=true' : ''}`
  return <GameImage url={url} alt="" className={className} fallback={<Trophy className="size-1/2" />} />
}

/** A country's flag (`id` = the country whose flag is shown: a created country shows the one it copies). */
export function CountryFlag({ id, size = 64, className, available, version, gameOnly, zoom, alt = '' }: { id: number; size?: number; className?: string; available?: boolean; version?: number | null; gameOnly?: boolean; zoom?: boolean; alt?: string }) {
  const url = `/api/image/flag/${id}?size=${size}${version ? `&own=${version}` : ''}${gameOnly ? '&game_only=true' : ''}`
  return <GameImage url={url} alt={alt} className={className} available={available} zoom={zoom} fallback={<Flag className="size-1/2" />} />
}

/** A menu picture of a stadium (`variant` = which of the game's pictures). */
/** `version` = changes when the picture does (a created stadium's picture comes from the project). */
export function StadiumImage({ id, variant, size, className, zoom, version, alt = '' }: { id: number; variant: number; size?: number; className?: string; zoom?: boolean; version?: string | null; alt?: string }) {
  const query = [size ? `size=${size}` : '', version ? `v=${encodeURIComponent(version)}` : ''].filter(Boolean).join('&')
  return <GameImage url={`/api/image/stadium/${id}/${variant}${query ? `?${query}` : ''}`} alt={alt} className={className} zoom={zoom} fallback={<ImageOff className="size-1/3" />} />
}

/** Reads a picture file the user chose as base64 (without the data: prefix). */
export function readPicture(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(String(reader.result).split(',', 2)[1] ?? '')
    reader.onerror = () => reject(reader.error)
    reader.readAsDataURL(file)
  })
}

export function ColorDot({ rgb, className }: { rgb: (number | null)[] | null | undefined; className?: string }) {
  if (!rgb || rgb.some((v) => v === null)) return null
  return <span className={cn('inline-block size-4 rounded-full border', className)} style={{ background: `rgb(${rgb.join(',')})` }} title={`RGB ${rgb.join(', ')}`} />
}
