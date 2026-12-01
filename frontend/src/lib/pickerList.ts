import { useQuery } from '@tanstack/react-query'
import type { ListParams } from '@/api/client'
import type { Page } from '@/api/types'
import { useToken } from '@/state/queries'

/** Asked per group: more than the dialog shows, as the caller may leave some out (the ones already chosen). */
const ASKED = 100

/** The two groups of an "add" dialog, each asked to the backend on its own (the created items, then the game's): one
 * list of both, cut in pages, would bring no game item when there are many created ones. */
export function usePickerList<T extends { id: number }>({
  kind,
  q,
  fetcher,
  params,
  open,
  keep = () => true,
}: {
  kind: 'leagues' | 'teams' | 'players' | 'stadiums'
  q: string
  fetcher: (p: ListParams) => Promise<Page<T>>
  params: ListParams
  open: boolean
  keep?: (item: T) => boolean
}) {
  const token = useToken()
  const { data, isLoading, isPlaceholderData } = useQuery({
    queryKey: [kind, token, 'picker', q, params],
    queryFn: async () => {
      const group = async (origin: 'new' | 'game') => (await fetcher({ ...params, q, origin, size: ASKED })).items
      const [created, game] = await Promise.all([group('new'), group('game')])
      return { created, game }
    },
    enabled: open && !!token,
    placeholderData: (previous) => previous,
  })
  const shown = (items: T[] = []) => items.filter(keep)
  return { created: shown(data?.created), game: shown(data?.game), loading: isLoading || isPlaceholderData }
}
