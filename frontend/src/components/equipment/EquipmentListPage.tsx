import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Loader2, Plus } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "@/api/client";
import type { EquipmentKind } from "@/api/types";
import { DateCells, DateHeads } from "@/components/common/dates";
import { OriginalBadge } from "@/components/common/detail";
import { NewItemDialog } from "@/components/common/NewItemDialog";
import { HideButton, OutOfPatchBadge } from "@/components/common/HideButton";
import {
  BulkActions,
  RowCheckbox,
  SelectAllCheckbox,
  SelectAllDialog,
  useListSelection,
} from "@/components/common/selection";
import {
  EquipmentThumb,
  EquipmentWarnings,
  equipmentPath,
  IMPORT_ONLY,
  KINDS,
  OverLimitBadge,
  PatchLimitCount,
  useEquipmentName,
  useEquipmentWarnings,
  useKindText,
} from "@/components/equipment/equipment";
import { Button } from "@/components/ui/button";
import {
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { useI18n } from "@/i18n";
import { useFrom } from "@/lib/back";
import {
  FilterBar,
  FilterSelect,
  LIST_PAGE,
  ListPageHeader,
  Pager,
  ScrollTable,
  SearchInput,
  SortHead,
  useListState,
} from "@/lib/list";
import { toast } from "@/lib/notify";
import { useList } from "@/state/queries";

const FILTERS = ["q", "origin", "status"] as const;

/** The boots, gloves or balls (the Street Studio's BootsPage / GlovesPage / BallsPage): the user's, then the game's
 * (original or edited), each with its picture, credits, who wears it and its code. */
export function EquipmentListPage({ kind }: { kind: EquipmentKind }) {
  const { t } = useI18n();
  const k = useKindText(kind);
  const qc = useQueryClient();
  const navigate = useNavigate();
  const nameOf = useEquipmentName();
  const warningsOf = useEquipmentWarnings();
  const navKey = KINDS[kind].nav;
  const from = useFrom({ key: navKey });
  const list = useListState(FILTERS);
  // filtered, sorted and paged by the backend: one request per page
  const { data, isFetching, error } = useList(
    "equipment",
    { ...list.request, kind },
    api.pickEquipment,
  );
  const items = data?.items ?? [];
  // the user's items can be deleted, the game's edited ones restored, in bulk (every page)
  const selection = useListSelection(
    items.filter((e) => e.is_new || e.edited).map((e) => e.code),
    data?.own_count,
    () => api.pickEquipment({ ...list.request, kind, own_ids: "true" }),
  );
  const sortState = {
    sort: list.sort,
    dir: list.dir,
    update: list.update,
    current: data?.sort ?? "",
    currentDir: data?.dir ?? "",
  };
  const [creating, setCreating] = useState(false);
  const refresh = () => {
    for (const key of ["equipment", "status"]) void qc.invalidateQueries({ queryKey: [key] });
  };
  const create = useMutation({
    mutationFn: (n: { name: string; copyOf: number | null }) =>
      api.createEquipment(kind, { name: n.name, copy_of: n.copyOf ?? undefined }),
    onSuccess: (item) => {
      setCreating(false);
      refresh();
      navigate(equipmentPath(kind, item.code), { state: from.state });
    },
    onError: (e: Error) => toast.error(e.message),
  });
  const hide = useMutation({
    mutationFn: ({ code, hidden }: { code: number; hidden: boolean }) =>
      api.setEquipmentHidden(kind, code, hidden),
    onSuccess: refresh,
    onError: (e: Error) => toast.error(e.message),
  });
  return (
    <div className={LIST_PAGE}>
      <ListPageHeader
        title={t(navKey)}
        description={k("description")}
        actions={
          <>
            {data?.limit && <PatchLimitCount limit={data.limit} />}
            {!IMPORT_ONLY.includes(kind) && (
              <Button
                size="sm"
                disabled={create.isPending}
                onClick={() => setCreating(true)}
              >
                {create.isPending ? <Loader2 className="animate-spin" /> : <Plus />}{" "}
                {k("new")}
              </Button>
            )}
          </>
        }
      />
      <NewItemDialog
        open={creating}
        onOpenChange={setCreating}
        title={k("new")}
        description={t("equipment.newHint")}
        label={k("name")}
        maxLength={60}
        pending={create.isPending}
        scratchHint={t("equipment.fromScratchHint")}
        copyLabel={k("copyOf")}
        copyHint={t("equipment.copyOfHint")}
        chooseLabel={k("choose")}
        placeholder={k("search")}
        source={{ kind: "equipment", fetcher: api.pickEquipment, params: { kind } }}
        groupLabels={[k("groupNew"), k("groupOriginal")]}
        toItem={(e) => ({
          key: e.code,
          icon: <EquipmentThumb kind={kind} item={e} />,
          title: nameOf(e),
          subtitle: t("equipment.code", { code: e.code }),
        })}
        chosen={(e) => (
          <>
            <EquipmentThumb kind={kind} item={e} className="h-5 w-8" /> {nameOf(e)}
          </>
        )}
        onCreate={(n) => create.mutate(n)}
      />
      <FilterBar active={list.active} onClear={list.clear} loading={isFetching}>
        <SearchInput
          value={list.values.q}
          onChange={(v) => list.update({ q: v })}
          placeholder={k("search")}
        />
        <FilterSelect
          value={list.values.origin}
          onChange={(v) => list.update({ origin: v })}
          allLabel={t("list.originAll")}
          options={[
            { value: "project", label: t("equipment.originProject") },
            { value: "original", label: t("list.originOriginal") },
            { value: "edited", label: t("equipment.originEdited") },
          ]}
        />
        <FilterSelect
          value={list.values.status}
          onChange={(v) => list.update({ status: v })}
          allLabel={t("equipment.statusAll")}
          options={[
            { value: "in", label: t("equipment.statusInPatch") },
            { value: "hidden", label: t("equipment.statusHidden") },
          ]}
        />
        <BulkActions
          kind={kind}
          selection={selection}
          invalidate={["equipment", "player", "team"]}
        />
      </FilterBar>
      <ScrollTable loading={isFetching} empty={!data}>
        <TableHeader>
          <TableRow>
            <TableHead className="w-8">
              <SelectAllCheckbox selection={selection} />
            </TableHead>
            <TableHead className="w-16" />
            <SortHead
              field="name"
              label={t("col.name")}
              state={sortState}
              className="w-full"
            />
            <SortHead
              field="credits"
              label={k("colCredits")}
              state={sortState}
              className="text-right"
            />
            <SortHead
              field="wearers"
              label={k("colWearers")}
              state={sortState}
              className="text-center"
            />
            <SortHead
              field="id"
              label="ID"
              state={sortState}
              className="text-center"
            />
            <DateHeads sort={sortState} />
            <TableHead className="w-28" />
            <TableHead className="w-12" />
          </TableRow>
        </TableHeader>
        <TableBody className={isFetching ? "opacity-70" : undefined}>
          {items.map((e) => (
            <TableRow
              key={e.code}
              className={
                e.is_new || e.edited ? undefined : "text-muted-foreground"
              }
            >
              <TableCell>
                {(e.is_new || e.edited) && (
                  <RowCheckbox selection={selection} value={e.code} />
                )}
              </TableCell>
              <TableCell>
                <EquipmentThumb
                  kind={kind}
                  item={e}
                  zoomLabel={nameOf(e)}
                />
              </TableCell>
              <TableCell data-grow>
                <span className="flex flex-wrap items-center gap-2">
                  <Link
                    to={equipmentPath(kind, e.code)}
                    state={from.state}
                    title={e.is_new ? undefined : k("editOriginalHint")}
                    className={
                      e.hidden
                        ? "font-medium text-muted-foreground underline-offset-4 hover:underline"
                        : "font-medium text-foreground underline-offset-4 hover:underline"
                    }
                  >
                    {nameOf(e)}
                  </Link>
                  {!e.is_new && <OriginalBadge edited={e.edited} />}
                  {e.hidden && <OutOfPatchBadge />}
                  {e.patch === "over" && (
                    <OverLimitBadge substitute={e.substitute} />
                  )}
                </span>
              </TableCell>
              <TableCell className="max-w-48 truncate text-right text-muted-foreground">
                {e.credits || (e.is_new ? "—" : "EA")}
              </TableCell>
              <TableCell
                className="text-center tabular-nums"
                title={e.wearers
                  .slice(0, 30)
                  .map((w) => w.name)
                  .join(", ")}
              >
                {e.wearer_count || "—"}
              </TableCell>
              <TableCell className="text-center tabular-nums">
                {e.code}
              </TableCell>
              <DateCells entry={e} />
              <TableCell>
                {e.is_new && (
                  <HideButton
                    hidden={e.hidden}
                    onToggle={() =>
                      hide.mutate({ code: e.code, hidden: !e.hidden })
                    }
                    hideHint={k("hideHint")}
                    showHint={k("showHint")}
                  />
                )}
              </TableCell>
              <TableCell>
                <EquipmentWarnings warnings={warningsOf(e)} />
              </TableCell>
            </TableRow>
          ))}
          {(data || error) && items.length === 0 && (
            <TableRow>
              <TableCell
                colSpan={10}
                className="py-10 text-center text-muted-foreground"
              >
                {error
                  ? k("originalsFailed", { error: (error as Error).message })
                  : k("noneFiltered")}
              </TableCell>
            </TableRow>
          )}
        </TableBody>
      </ScrollTable>
      {data && (
        <Pager
          page={data.page}
          pages={data.pages}
          total={data.total}
          size={data.size}
          onPage={(page, size) =>
            list.update({ page, ...(size ? { size } : {}) }, false)
          }
        />
      )}
      <SelectAllDialog selection={selection} />
    </div>
  );
}
