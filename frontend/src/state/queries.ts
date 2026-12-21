import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useMemo } from 'react'
import { api, type ListParams } from '@/api/client'
import type { NotificationQuery, ProjectIssue, Ref } from '@/api/types'

/** How long the status is taken as it is: every part of a screen reads it, and each one asked for it again when it
 * appeared. Every save invalidates 'status', which asks at once; this only catches what changes elsewhere (the backend
 * started again, another tab). */
const STATUS_FRESH = 30_000

/** The backend status; polled while the game is being prepared or a job runs. */
export function useStatus() {
  return useQuery({
    queryKey: ['status'],
    queryFn: api.status,
    staleTime: STATUS_FRESH,
    refetchInterval: (q) => {
      const s = q.state.data
      return s && (s.game.state === 'building' || s.job?.state === 'running') ? 500 : false
    },
  })
}

/** The token of the prepared game: part of every query key and picture URL, so another game never mixes in. */
export function useToken() {
  return useStatus().data?.game.token ?? ''
}

/** `enabled` false: no request (e.g. a picker dialog that is closed). `scope`: a query of its own even with the same
 * params as another list (a picker over a list page: sharing the query, the page's loading bar ran with the picker's
 * requests); still under `kind`, so invalidating the kind refreshes it too. */
export function useList<T>(
  kind: string, // the first part of the query key: invalidating it refreshes the list
  params: ListParams,
  fetcher: (p: ListParams) => Promise<T>,
  { enabled = true, scope = 'page' }: { enabled?: boolean; scope?: string } = {},
) {
  const token = useToken()
  const lang = useStatus().data?.names_language
  return useQuery({ queryKey: [kind, token, lang, params, scope], queryFn: () => fetcher(params), placeholderData: keepPreviousData, enabled: !!token && enabled })
}

const NO_POSITIONS: Ref[] = []

/** The positions of the pitch (always the same): the status brings them, so no screen asks for them. */
export const usePositions = () => useStatus().data?.positions ?? NO_POSITIONS

/** The values the player's codes can have, the same for every player: only the tabs that offer them ask for it (they
 * come from the game's files). */
export function usePlayerOptions(wanted = true) {
  const token = useToken()
  return useQuery({ queryKey: ['player-options', token], queryFn: api.playerOptions, enabled: !!token && wanted, staleTime: Infinity }).data
}

/** The lists behind the filters of the list screens; a detail screen gets all it needs with its own request. */
export function useOptions() {
  const token = useToken()
  const lang = useStatus().data?.names_language
  return useQuery({ queryKey: ['options', token, lang], queryFn: api.options, enabled: !!token, staleTime: Infinity })
}

const NO_ISSUES: ProjectIssue[] = []

/** The project's problems. Under the 'status' key: every save already refreshes the status, so they follow it. */
export function useProjectIssues() {
  const token = useToken()
  const lang = useStatus().data?.names_language
  const query = useQuery({ queryKey: ['status', 'issues', token, lang], queryFn: api.issues, enabled: !!token, staleTime: STATUS_FRESH })
  return query.data?.issues ?? NO_ISSUES
}

/** The problems of one league/team/player (optionally of one field). */
export function useIssues(kind: 'league' | 'team' | 'player' | 'stadium' | 'adboard' | 'tournament', id: number | undefined, field?: string) {
  const issues = useProjectIssues()
  return useMemo(
    () => issues.filter((i) => i.kind === kind && i.id === id && (field === undefined || i.field === field)),
    [issues, kind, id, field],
  )
}

// notification center: the screens show their own errors
export const useUnreadNotifications = () =>
  useQuery({ queryKey: ['notifications', 'unread'], queryFn: () => api.notifications({ state: 'unread', limit: 5 }) })

export const useNotificationPage = (q: NotificationQuery) =>
  useQuery({ queryKey: ['notifications', 'page', q], queryFn: () => api.notifications(q), placeholderData: keepPreviousData })
