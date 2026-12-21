import { useMutation, useQueryClient } from '@tanstack/react-query'
import { LayoutGrid, Loader2, Plus } from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api } from '@/api/client'
import { OriginalBadge } from '@/components/common/detail'
import { HideButton, OutOfPatchBadge } from '@/components/common/HideButton'
import { NewItemDialog } from '@/components/common/NewItemDialog'
import { Button } from '@/components/ui/button'
import { TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { useI18n } from '@/i18n'
import { useFrom } from '@/lib/back'
import { FilterBar, FilterSelect, LIST_PAGE, ListPageHeader, Pager, ScrollTable, SearchInput, SortHead, useListState } from '@/lib/list'
import { toast } from '@/lib/notify'
import { useList, useOptions } from '@/state/queries'

const FILTERS = ['q', 'origin'] as const

/** The positions of a formation in the game's short names, goalkeeper left out ("RB RCB LCB LB ..."). */
export function usePositionsText() {
  const positions = useOptions().data?.positions ?? []
  return (codes: number[]) => codes.slice(1).map((c) => positions.find((p) => p.id === c)?.name ?? String(c)).join(' ')
}

/** The formations (laid out like the boards list): the user's, then the game's 33 (read only: copy one to change it).
 * Each of the user's goes into the patch as a formation of its own that any team may take. */
export function FormationsPage() {
  const { t } = useI18n()
  const qc = useQueryClient()
  const navigate = useNavigate()
  const from = useFrom({ key: 'nav.formations' })
  const text = usePositionsText()
  const list = useListState(FILTERS)
  // filtered, sorted and paged by the backend: one request per page
  const { data, isFetching } = useList('formations', list.request, api.pickFormations)
  const rows = data?.items ?? []
  const sortState = { sort: list.sort, dir: list.dir, update: list.update, current: data?.sort ?? '', currentDir: data?.dir ?? '' }
  const [creating, setCreating] = useState(false)
  const create = useMutation({
    mutationFn: (n: { name: string; copyOf: number | null }) => api.createFormation({ name: n.name, copy_of: n.copyOf ?? undefined }),
    onSuccess: (f) => {
      setCreating(false)
      void qc.invalidateQueries({ queryKey: ['formations'] })
      void qc.invalidateQueries({ queryKey: ['status'] })
      navigate(`/formations/${f.id}`, { state: from.state })
    },
    onError: (e: Error) => toast.error(e.message),
  })
  const hide = useMutation({
    mutationFn: ({ id, hidden }: { id: number; hidden: boolean }) => api.setFormationHidden(id, hidden),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['formations'] })
      void qc.invalidateQueries({ queryKey: ['issues'] })
    },
    onError: (e: Error) => toast.error(e.message),
  })
  return (
    <div className={LIST_PAGE}>
      <ListPageHeader
        title={t('formations.title')}
        description={t('formations.subtitle', { max: data?.max ?? 899 })}
        actions={
          <Button size="sm" disabled={create.isPending} onClick={() => setCreating(true)}>
            {create.isPending ? <Loader2 className="animate-spin" /> : <Plus />} {t('formations.new')}
          </Button>
        }
      />
      <NewItemDialog
        copyOnly
        open={creating}
        onOpenChange={setCreating}
        title={t('formations.new')}
        description={t('formations.newHint')}
        label={t('formations.name')}
        maxLength={24}
        pending={create.isPending}
        scratchHint=""
        copyLabel={t('formations.copyOf')}
        copyHint={t('formations.copyOfHint')}
        chooseLabel={t('formations.choose')}
        placeholder={t('formations.search')}
        source={{ kind: 'formations', fetcher: api.pickFormations }}
        groupLabels={[t('formations.groupNew'), t('formations.groupOriginal')]}
        toItem={(f) => ({ key: f.id, icon: <LayoutGrid className="size-5 text-muted-foreground" />, title: f.name, subtitle: text(f.positions) })}
        chosen={(f) => f.name}
        onCreate={(n) => create.mutate(n)}
      />
      <FilterBar active={list.active} onClear={list.clear} loading={isFetching}>
        <SearchInput value={list.values.q} onChange={(v) => list.update({ q: v })} placeholder={t('formations.search')} />
        <FilterSelect
          value={list.values.origin}
          onChange={(v) => list.update({ origin: v })}
          allLabel={t('list.originAll')}
          options={[
            { value: 'project', label: t('formations.originProject') },
            { value: 'original', label: t('list.originOriginal') },
          ]}
        />
      </FilterBar>
      <ScrollTable loading={isFetching} empty={!data}>
        <TableHeader>
          <TableRow>
            <SortHead field="name" label={t('col.name')} state={sortState} />
            <TableHead className="w-full">{t('formations.colPositions')}</TableHead>
            <SortHead field="teams" label={t('formations.colTeams')} state={sortState} className="text-center" />
            <SortHead field="id" label="ID" state={sortState} className="text-center" />
            <TableHead className="w-28" />
          </TableRow>
        </TableHeader>
        <TableBody className={isFetching ? 'opacity-70' : undefined}>
          {rows.map((f) => (
            <TableRow key={f.id} className={f.is_new ? undefined : 'text-muted-foreground'}>
              <TableCell className="whitespace-nowrap">
                <span className="flex items-center gap-2">
                  <Link
                    to={`/formations/${f.id}`}
                    state={from.state}
                    className={f.hidden ? 'font-medium text-muted-foreground underline-offset-4 hover:underline' : 'font-medium text-foreground underline-offset-4 hover:underline'}
                  >
                    {f.name}
                  </Link>
                  {!f.is_new && <OriginalBadge />}
                  {f.hidden && <OutOfPatchBadge />}
                </span>
              </TableCell>
              <TableCell data-grow className="text-muted-foreground">
                {text(f.positions)}
              </TableCell>
              <TableCell className="text-center tabular-nums">{f.teams || '—'}</TableCell>
              <TableCell className="text-center tabular-nums">{f.id}</TableCell>
              <TableCell>
                {f.is_new && <HideButton hidden={!!f.hidden} onToggle={() => hide.mutate({ id: f.id, hidden: !f.hidden })} hideHint={t('formations.hideHint')} showHint={t('formations.showHint')} />}
              </TableCell>
            </TableRow>
          ))}
          {data && rows.length === 0 && (
            <TableRow>
              <TableCell colSpan={5} className="py-10 text-center text-muted-foreground">
                {t('list.empty')}
              </TableCell>
            </TableRow>
          )}
        </TableBody>
      </ScrollTable>
      {data && (
        <Pager page={data.page} pages={data.pages} total={data.total} size={data.size} onPage={(page, size) => list.update({ page, ...(size ? { size } : {}) }, false)} />
      )}
    </div>
  )
}
