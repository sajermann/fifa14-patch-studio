import { useQuery } from '@tanstack/react-query'
import { ImageOff, Loader2, RotateCcw, Upload } from 'lucide-react'
import { useRef, useState } from 'react'
import { api } from '@/api/client'
import type { EditForm, InterfaceDetail, InterfaceGroup, InterfacePicture } from '@/api/types'
import { EntryDates } from '@/components/common/dates'
import { OriginalBadge, Section } from '@/components/common/detail'
import { EditActions, useEntityForm } from '@/components/common/edit'
import { readPicture, ZoomDialog } from '@/components/common/pictures'
import { LoadingBlock } from '@/components/layout/LoadingBlock'
import { Button } from '@/components/ui/button'
import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { hasMessage, useI18n, type MessageKey } from '@/i18n'
import { toast } from '@/lib/notify'
import { cn } from '@/lib/utils'
import { useToken } from '@/state/queries'

/** A picture chosen and not saved yet (base64, and how the game will draw it: the backend's preview), or 'restore'. */
type Pending = { data: string; url: string } | 'restore'

/** The pictures of the game's interface outside the main menu (new screen: the Street Studio has no interface
 * editor; the main menu's pictures are in Menus): one tab per part of the game, each picture with Replace and back to
 * the original. Saved as one screen (Save / Discard / back to the game's). */
export function InterfacePage() {
  const { t } = useI18n()
  const token = useToken()
  const queryKey = ['interface', token]
  const { data, isLoading, error } = useQuery({ queryKey, queryFn: () => api.interfacePictures(), enabled: !!token })
  const [pending, setPending] = useState<Record<string, Pending>>({})
  const [tab, setTab] = useState<InterfaceGroup['id']>('backgrounds')
  const drop = (p: Pending | undefined) => {
    if (p && p !== 'restore') URL.revokeObjectURL(p.url)
  }
  const clearPending = () =>
    setPending((all) => {
      Object.values(all).forEach(drop)
      return {}
    })
  const setSlot = (slot: string, p: Pending | null) =>
    setPending((all) => {
      drop(all[slot])
      const next = { ...all }
      if (p === null) delete next[slot]
      else next[slot] = p
      return next
    })
  // the screen's own state (pictures) goes through the common form for Save / Discard / back to the game's
  const entity = useEntityForm<InterfaceDetail & EditForm>({
    kind: 'interface',
    data: data ? { ...data, values: {}, saved: {}, fields: [] } : undefined,
    queryKey,
    invalidate: ['interface'],
    save: async () => {
      const pictures: Record<string, string | null> = {}
      for (const [slot, p] of Object.entries(pending)) pictures[slot] = p === 'restore' ? null : p.data
      const saved = await api.saveInterface(pictures)
      clearPending()
      return { ...saved, values: {}, saved: {}, fields: [] }
    },
    reset: async () => {
      clearPending()
      return { ...(await api.resetInterface()), values: {}, saved: {}, fields: [] }
    },
    extraDirty: Object.keys(pending).length > 0,
    onDiscard: clearPending,
  })
  if (isLoading) return <LoadingBlock />
  if (!data) return <p className="text-muted-foreground">{error?.message ?? t('list.empty')}</p>
  const group = data.groups.find((g) => g.id === tab) ?? data.groups[0]

  return (
    // the title and the tabs stay in place: only the pictures scroll, inside their card
    <div className="flex h-full min-h-[32rem] flex-col gap-4">
      <div className="flex flex-wrap justify-between gap-x-4 gap-y-3">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <h1 className="text-2xl font-semibold">{t('interface.title')}</h1>
            <OriginalBadge edited={data.edited} />
          </div>
          <EntryDates entry={{ created_at: null, updated_at: data.updated_at }} />
          <p className="mt-1 max-w-3xl text-sm text-muted-foreground">{t('interface.intro')}</p>
        </div>
        <EditActions edited={data.edited} entity={entity} />
      </div>

      {group ? (
        <>
          <Tabs value={group.id} onValueChange={(v) => setTab(v as InterfaceGroup['id'])}>
            <TabsList className="h-auto flex-wrap">
              {data.groups.map((g) => (
                <TabsTrigger key={g.id} value={g.id}>
                  {t(`interface.group.${g.id}` as MessageKey)} ({g.pictures.length})
                </TabsTrigger>
              ))}
            </TabsList>
          </Tabs>
          <Section key={group.id} scroll className="flex-1" title={t(`interface.group.${group.id}` as MessageKey)} description={t(`interface.hint.${group.id}` as MessageKey)}>
            <div className={cn('grid gap-4 sm:grid-cols-2', group.id !== 'backgrounds' && 'xl:grid-cols-3')}>
              {group.pictures.map((pic) => (
                <PictureCard key={pic.slot} pic={pic} token={token ?? ''} pending={pending[pic.slot]} setPending={(p) => setSlot(pic.slot, p)} />
              ))}
            </div>
          </Section>
        </>
      ) : (
        <p className="text-muted-foreground">{t('list.empty')}</p>
      )}
    </div>
  )
}

/** One picture: as the game will draw it (a click opens it big), Replace and back to the original. */
function PictureCard({ pic, token, pending, setPending }: { pic: InterfacePicture; token: string; pending: Pending | undefined; setPending: (p: Pending | null) => void }) {
  const { t } = useI18n()
  const input = useRef<HTMLInputElement>(null)
  // the few pictures with a name of their own; the others go by their file's
  const key = `interface.name.${pic.name}`
  const name = hasMessage(key) ? t(key as MessageKey) : pic.name
  const [busy, setBusy] = useState(false)
  const [zoom, setZoom] = useState(false)
  const hasOwn = pending === 'restore' ? false : !!pending || pic.version !== null
  const own = pending === 'restore' ? null : pic.version
  const url =
    pending && pending !== 'restore'
      ? pending.url
      : `/api/interface/picture?slot=${encodeURIComponent(pic.slot)}${own === null ? '&game_only=true' : `&v=${own}`}&t=${token}`
  // the game's picture of some places cannot be read: nothing to show until the user picks one
  const hidden = !pic.preview && !(pending && pending !== 'restore') && own === null
  const pick = async (file: File) => {
    setBusy(true)
    try {
      const data = await readPicture(file)
      const shown = await api.interfacePreview(pic.slot, data)
      setPending({ data, url: URL.createObjectURL(shown) })
    } catch (e) {
      toast.error((e as Error).message)
    } finally {
      setBusy(false)
    }
  }
  return (
    <div className="flex min-w-0 flex-col gap-2">
      <div
        className="flex items-center justify-center overflow-hidden rounded-lg border border-dashed bg-[repeating-conic-gradient(var(--muted)_0_25%,transparent_0_50%)] bg-[length:16px_16px]"
        style={{ aspectRatio: `${pic.size[0]} / ${pic.size[1]}` }}
      >
        {busy ? (
          <Loader2 className="animate-spin" />
        ) : hidden ? (
          <span className="flex flex-col items-center gap-2 p-4 text-center text-sm text-muted-foreground">
            <ImageOff /> {t('interface.noPreview')}
          </span>
        ) : (
          <img src={url} alt={name} loading="lazy" className="size-full cursor-zoom-in object-contain" onClick={() => setZoom(true)} />
        )}
      </div>
      <ZoomDialog open={zoom} onOpenChange={setZoom} src={url} alt={name} />
      <input
        ref={input}
        type="file"
        accept="image/png,image/jpeg,image/webp,image/bmp,image/gif"
        className="hidden"
        onChange={(e) => {
          const file = e.target.files?.[0]
          e.target.value = ''
          if (file) void pick(file)
        }}
      />
      <p className="text-xs break-words text-muted-foreground">{t('interface.pictureSize', { name, width: pic.size[0], height: pic.size[1] })}</p>
      {pending && <p className="text-xs text-amber-600 dark:text-amber-400">{t(pending === 'restore' ? 'menus.pictureRemovePending' : 'menus.picturePending')}</p>}
      <div className="mt-auto flex flex-wrap justify-end gap-2">
        <Button variant="outline" size="sm" disabled={busy} onClick={() => input.current?.click()}>
          <Upload /> {t('common.replace')}
        </Button>
        <Button variant="outline" size="sm" disabled={busy || !hasOwn} onClick={() => setPending(pic.version !== null ? 'restore' : null)}>
          <RotateCcw /> {t('edit.restore')}
        </Button>
      </div>
    </div>
  )
}
