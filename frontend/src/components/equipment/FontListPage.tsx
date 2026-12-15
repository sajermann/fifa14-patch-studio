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
  useEquipmentList,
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
  ALL,
  FilterBar,
  FilterSelect,
  LIST_PAGE,
  ScrollTable,
  SearchInput,
  SortHead,
  useLocalSort,
} from "@/lib/list";
import { toast } from "@/lib/notify";

const FONT_KINDS: FontKind[] = ["numberfont", "namefont"];
const KIND_LABELS: Record<FontKind, MessageKey> = {
  numberfont: "fonts.typeNumber",
  namefont: "fonts.typeName",
};

/** A row's key in the list: both kinds have their own ids (0 to 9999), so a name font's goes above them. */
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
  const numbers = useEquipmentList("numberfont");
  const names = useEquipmentList("namefont");
  const isLoading = numbers.isLoading || names.isLoading;
  const isFetching = numbers.isFetching || names.isFetching;
  const error = numbers.error ?? names.error;
  const all = [...(numbers.data?.items ?? []), ...(names.data?.items ?? [])];
  const [type, setType] = useState(ALL);
  const [q, setQ] = useState("");
  const [origin, setOrigin] = useState(ALL);
  const [status, setStatus] = useState(ALL);
  const query = q.trim().toLowerCase();
  const filtered = all.filter(
    (e) =>
      (type === ALL || e.kind === type) &&
      (nameOf(e).toLowerCase().includes(query) ||
        (e.credits || (e.is_new ? "" : "EA")).toLowerCase().includes(query) ||
        String(e.code).includes(query)) &&
      (origin === ALL ||
        (origin === "project"
          ? e.is_new
          : origin === "edited"
            ? e.edited
            : !e.is_new)) &&
      (status === ALL || (status === "hidden" ? e.hidden : !e.hidden)),
  );
  const sorted = useLocalSort(filtered, {
    name: (e) => nameOf(e),
    type: (e) => (e.kind === "namefont" ? 1 : 0),
    credits: (e) => e.credits || (e.is_new ? "" : "EA"),
    wearers: (e) => e.wearer_count,
    id: (e) => e.code,
    created_at: (e) => e.created_at,
    updated_at: (e) => e.updated_at,
  });
  const items = sorted.rows;
  // the user's items can be deleted, the game's edited ones restored, in bulk
  const pickable = items.filter((e) => e.is_new || e.edited).map(keyOf);
  const selection = useListSelection(pickable, pickable);
  const [kind, setKind] = useState<FontKind>("numberfont"); // the one being created
  const [creating, setCreating] = useState(false);
  const kindText = useKindText(kind);
  const ofKind = all.filter((e) => e.kind === kind);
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
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-2xl font-semibold">{t("nav.fonts")}</h1>
          <p className="text-sm text-muted-foreground">{k("description")}</p>
        </div>
        <div className="flex items-center gap-3">
          {numbers.data?.limit && (
            <PatchLimitCount limit={numbers.data.limit} />
          )}
          {names.data?.limit && <PatchLimitCount limit={names.data.limit} />}
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <Button size="sm" disabled={create.isPending || isLoading}>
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
          <NewItemDialog
            loading={isLoading}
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
            groups={(query) => {
              const found = ofKind.filter(
                (e) =>
                  !query ||
                  nameOf(e).toLowerCase().includes(query) ||
                  String(e.code).includes(query),
              );
              const item = (e: Equipment) => ({
                key: e.code,
                icon: <EquipmentThumb kind={kind} item={e} />,
                title: nameOf(e),
                subtitle: t("equipment.code", { code: e.code }),
              });
              return [
                { label: kindText("groupNew"), items: found.filter((e) => e.is_new).map(item) },
                { label: kindText("groupOriginal"), items: found.filter((e) => !e.is_new).map(item) },
              ];
            }}
            chosen={(code) => {
              const e = ofKind.find((x) => x.code === code);
              return (
                <>
                  <EquipmentThumb kind={kind} item={e} code={code} className="h-5 w-8" /> {e ? nameOf(e) : `#${code}`}
                </>
              );
            }}
            onCreate={(n) => create.mutate(n)}
          />
        </div>
      </div>
      <FilterBar
        active={
          !!q || type !== ALL || origin !== ALL || status !== ALL
        }
        onClear={() => (
          setQ(""),
          setType(ALL),
          setOrigin(ALL),
          setStatus(ALL)
        )}
        loading={isFetching}
      >
        <SearchInput value={q} onChange={setQ} placeholder={k("search")} />
        <FilterSelect
          value={type}
          onChange={setType}
          allLabel={k("typeAll")}
          options={FONT_KINDS.map((f) => ({
            value: f,
            label: t(KIND_LABELS[f]),
          }))}
        />
        <FilterSelect
          value={origin}
          onChange={setOrigin}
          allLabel={t("list.originAll")}
          options={[
            { value: "project", label: t("equipment.originProject") },
            { value: "original", label: t("list.originOriginal") },
            { value: "edited", label: t("equipment.originEdited") },
          ]}
        />
        <FilterSelect
          value={status}
          onChange={setStatus}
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
      <ScrollTable loading={isFetching} empty={!numbers.data && !names.data}>
        <TableHeader>
          <TableRow>
            <TableHead className="w-8">
              <SelectAllCheckbox selection={selection} />
            </TableHead>
            <TableHead className="w-16" />
            <SortHead
              field="name"
              label={t("col.name")}
              state={sorted.state}
              className="w-full"
            />
            <SortHead
              field="type"
              label={k("colType")}
              state={sorted.state}
              className="text-center"
            />
            <TableHead>{k("colColors")}</TableHead>
            <SortHead
              field="credits"
              label={k("colCredits")}
              state={sorted.state}
              className="text-right"
            />
            <SortHead
              field="wearers"
              label={k("colWearers")}
              state={sorted.state}
              className="text-center"
            />
            <SortHead
              field="id"
              label="ID"
              state={sorted.state}
              className="text-center"
            />
            <DateHeads sort={sorted.state} />
            <TableHead className="w-28" />
            <TableHead className="w-12" />
          </TableRow>
        </TableHeader>
        <TableBody>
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
                <EquipmentThumb kind={e.kind} item={e} />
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
          {!isLoading && items.length === 0 && (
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
      <SelectAllDialog selection={selection} />
    </div>
  );
}
