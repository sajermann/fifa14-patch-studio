import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ChevronDown, Loader2, Plus } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "@/api/client";
import type { Equipment } from "@/api/types";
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
  type FontKind,
  KINDS,
  OverLimitBadge,
  PatchLimitCount,
  useEquipmentName,
  useEquipmentWarnings,
  useKindText,
} from "@/components/equipment/equipment";
import { FontSwatches } from "@/components/equipment/fonts";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import {
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { useI18n, type MessageKey } from "@/i18n";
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

const FONT_KINDS: FontKind[] = ["numberfont", "namefont"];
const FILTERS = ["q", "type", "origin", "status"] as const;
const KIND_LABELS: Record<FontKind, MessageKey> = {
  numberfont: "fonts.typeNumber",
  namefont: "fonts.typeName",
};

/** A row's key in the list: both kinds have their own ids (0 to 9999), so a name font's goes above them (the backend's
 * own_ids too: queries.NAMES_FROM). */
const NAMES_FROM = 10000;
const keyOf = (e: Equipment) =>
  e.code + (e.kind === "namefont" ? NAMES_FROM : 0);

/** The fonts of the kits, numbers and names (EquipmentListPage with both kinds in one table): the user's, then the
 * game's (original or edited), each with how it looks, its colors, the teams with a kit that shows it and its id. */
export function FontListPage() {
  const { t } = useI18n();
  const k = (key: string, vars?: Record<string, string | number>) =>
    t(`fonts.${key}` as MessageKey, vars);
  const qc = useQueryClient();
  const navigate = useNavigate();
  const nameOf = useEquipmentName();
  const warningsOf = useEquipmentWarnings();
  const from = useFrom({ key: "nav.fonts" });
  const list = useListState(FILTERS);
  // both kinds in one list, filtered, sorted and paged by the backend: one request per page
  const { data, isFetching, error } = useList(
    "equipment",
    { ...list.request, kind: "fonts" },
    api.pickEquipment,
  );
  const items = data?.items ?? [];
  // the user's items can be deleted, the game's edited ones restored, in bulk (every page)
  const selection = useListSelection(
    items.filter((e) => e.is_new || e.edited).map(keyOf),
    data?.own_count,
    () => api.pickEquipment({ ...list.request, kind: "fonts", own_ids: "true" }),
  );
  const sortState = {
    sort: list.sort,
    dir: list.dir,
    update: list.update,
    current: data?.sort ?? "",
    currentDir: data?.dir ?? "",
  };
  const [kind, setKind] = useState<FontKind>("numberfont"); // the one being created
  const [creating, setCreating] = useState(false);
  const kindText = useKindText(kind);
  const refresh = () => {
    for (const key of ["equipment", "kit-fonts", "status"])
      void qc.invalidateQueries({ queryKey: [key] });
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
    mutationFn: (e: Equipment) =>
      api.setEquipmentHidden(e.kind, e.code, !e.hidden),
    onSuccess: refresh,
    onError: (e: Error) => toast.error(e.message),
  });
  return (
    <div className={LIST_PAGE}>
      <ListPageHeader
        title={t("nav.fonts")}
        description={k("description")}
        actions={
          <>
            {FONT_KINDS.map((f) => {
              const limit = data?.limits[f];
              return limit && <PatchLimitCount key={f} limit={limit} />;
            })}
            <DropdownMenu>
              <DropdownMenuTrigger asChild>
                <Button size="sm" disabled={create.isPending || !data}>
                  {create.isPending ? (
                    <Loader2 className="animate-spin" />
                  ) : (
                    <Plus />
                  )}{" "}
                  {k("new")} <ChevronDown />
                </Button>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end" className="w-auto">
                {FONT_KINDS.map((f) => {
                  const Icon = KINDS[f].icon;
                  return (
                    <DropdownMenuItem
                      key={f}
                      onSelect={() => {
                        setKind(f);
                        setCreating(true);
                      }}
                    >
                      <Icon /> {t(`${KINDS[f].t}.new` as MessageKey)}
                    </DropdownMenuItem>
                  );
                })}
              </DropdownMenuContent>
            </DropdownMenu>
          </>
        }
      />
      <NewItemDialog
        open={creating}
        onOpenChange={setCreating}
        key={kind}
        title={kindText("new")}
        description={t("equipment.newHint")}
        label={kindText("name")}
        maxLength={60}
        pending={create.isPending}
        scratchHint={t("equipment.fromScratchHint")}
        copyLabel={kindText("copyOf")}
        copyHint={t("equipment.copyOfHint")}
        chooseLabel={kindText("choose")}
        placeholder={kindText("search")}
        source={{ kind: "equipment", fetcher: api.pickEquipment, params: { kind } }}
        groupLabels={[kindText("groupNew"), kindText("groupOriginal")]}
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
          value={list.values.type}
          onChange={(v) => list.update({ type: v })}
          allLabel={k("typeAll")}
          options={FONT_KINDS.map((f) => ({
            value: f,
            label: t(KIND_LABELS[f]),
          }))}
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
          kind="numberfont"
          split={(keys) => [
            ["numberfont", keys.filter((key) => key < NAMES_FROM)],
            [
              "namefont",
              keys
                .filter((key) => key >= NAMES_FROM)
                .map((key) => key - NAMES_FROM),
            ],
          ]}
          selection={selection}
          invalidate={["equipment", "team", "kit-fonts"]}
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
              field="type"
              label={k("colType")}
              state={sortState}
              className="text-center"
            />
            <TableHead>{k("colColors")}</TableHead>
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
              key={keyOf(e)}
              className={
                e.is_new || e.edited ? undefined : "text-muted-foreground"
              }
            >
              <TableCell>
                {(e.is_new || e.edited) && (
                  <RowCheckbox selection={selection} value={keyOf(e)} />
                )}
              </TableCell>
              <TableCell>
                <EquipmentThumb kind={e.kind} item={e} zoomLabel={nameOf(e)} />
              </TableCell>
              <TableCell data-grow>
                <span className="flex flex-wrap items-center gap-2">
                  <Link
                    to={equipmentPath(e.kind, e.code)}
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
                    <OverLimitBadge kind={e.kind} substitute={e.substitute} />
                  )}
                </span>
              </TableCell>
              <TableCell className="text-center">
                {t(KIND_LABELS[e.kind as FontKind])}
              </TableCell>
              <TableCell>
                {e.colors && <FontSwatches colors={e.colors} />}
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
                    onToggle={() => hide.mutate(e)}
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
                colSpan={12}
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
