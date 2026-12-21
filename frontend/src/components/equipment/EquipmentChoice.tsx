import { AlertTriangle, Info, Repeat } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "@/api/client";
import type { Equipment, EquipmentKind, FieldValue, WornEquipment } from "@/api/types";
import { Section } from "@/components/common/detail";
import {
  PickerDialog,
  type PickerGroup,
} from "@/components/common/PickerDialog";
import {
  equipmentPath,
  EquipmentThumb,
  useEquipmentName,
} from "@/components/equipment/equipment";
import { ListedNote } from "@/components/equipment/EquipmentEditPage";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { useI18n, type MessageKey } from "@/i18n";
import { useFrom } from "@/lib/back";
import { pickedRow, usePickerList } from "@/lib/pickerList";

/** The kinds a player or team picks here (the generic eyes and hair are picked on the player's Look tab, the kit fonts
 * on the team's kits). */
type WornKind = Exclude<
  EquipmentKind,
  "eyes" | "hair" | "numberfont" | "namefont" | "beard"
>;

const FIELD: Record<WornKind, string> = {
  boot: "shoetypecode",
  glove: "gkglovetypecode",
  ball: "balltype",
};
const TEXTS: Record<WornKind, string> = {
  boot: "playerBoots",
  glove: "playerGloves",
  ball: "teamBall",
};
const GOALKEEPER = 0; // preferredposition1 of a goalkeeper

/** What a player wears (boot, goalkeeper glove) or a team plays with (ball), picked from the project's and the
 * game's items (the Street Studio's PlayerBoots / PlayerGloves card): saved with the player or the team (Save). */
export function EquipmentChoice({
  kind,
  worn,
  owner,
  values,
  fields,
  setField,
  preferredPosition,
}: {
  kind: WornKind;
  /** What the player or team wears, saved and in the game (their detail brings it). */
  worn: WornEquipment[];
  owner: string;
  values: Record<string, FieldValue>;
  fields: Record<string, FieldValue>;
  setField: (name: string, value: number | null) => void;
  /** A player's preferred position (as saved or being edited): the glove only shows on a goalkeeper. */
  preferredPosition?: number | null;
}) {
  const { t } = useI18n();
  const tx = (key: string, vars?: Record<string, string | number>) =>
    t(`${TEXTS[kind]}.${key}` as MessageKey, vars);
  const nameOf = useEquipmentName();
  const from = useFrom(owner);
  const [picking, setPicking] = useState(false);
  // what a player or team can wear: without the user's hidden items
  const pick = usePickerList({
    kind: "equipment",
    fetcher: api.pickEquipment,
    params: { kind, visible: "true" },
    open: picking,
    remember: `equipment-${kind}`,
  });
  const field = FIELD[kind];
  const picked = typeof fields[field] === "number";
  const code = (picked ? fields[field] : values[field]) as
    number | null | undefined;
  // the one it wears, else one just picked (saved with the page)
  const item =
    worn.find((e) => e.code === code) ??
    pickedRow<Equipment>(`equipment-${kind}`, code);
  const name = item ? nameOf(item) : code ? `Original ${code}` : tx("none");

  const entry = (e: Equipment) => ({
    key: e.code,
    icon: <EquipmentThumb kind={kind} item={e} />,
    title: nameOf(e),
    subtitle: (
      <span>
        {t("equipment.code", { code: e.code })}
        {e.credits && ` · ${e.credits}`}
        {!e.listed && ` · ${t("gloves.notListed")}`}
      </span>
    ),
    disabled: e.is_new && !e.complete,
  });
  const groups: PickerGroup<number>[] = [
    { label: t(`${kind}s.groupNew` as MessageKey), items: pick.created.map(entry) },
    { label: t(`${kind}s.groupOriginal` as MessageKey), items: pick.game.map(entry) },
  ];
  const notKeeper =
    kind === "glove" &&
    code != null &&
    code > 0 &&
    preferredPosition != null &&
    preferredPosition !== GOALKEEPER;

  return (
    <Section
      className="min-w-0"
      title={tx("title")}
      description={tx("description")}
      action={
        picked && (
          <Button
            variant="ghost"
            size="sm"
            onClick={() => setField(field, null)}
          >
            <Repeat /> {t("playerBoots.useDefault")}
          </Button>
        )
      }
    >
      <div className="grid grid-cols-1 gap-3">
        <div className="flex items-center gap-3 rounded-lg border p-3">
          <EquipmentThumb
            kind={kind}
            item={item}
            code={code || undefined}
            className="h-12 w-20"
          />
          <div className="min-w-0 flex-1">
            <p className="truncate font-medium">
              {code ? (
                <Link
                  className="underline-offset-2 hover:underline"
                  to={equipmentPath(kind, code)}
                  state={from.state}
                >
                  {name}
                </Link>
              ) : (
                name
              )}
              {!picked && (
                <Badge variant="outline" className="ml-2 font-normal">
                  {t("common.default")}
                </Badge>
              )}
            </p>
            <p className="truncate text-xs text-muted-foreground">
              {code ? t("equipment.code", { code }) : tx("noneHint")}
              {item?.credits &&
                ` · ${t("playerBoots.credits", { credits: item.credits })}`}
            </p>
          </div>
          <Button
            variant="outline"
            size="sm"
            className="shrink-0"
            onClick={() => setPicking(true)}
          >
            {t("playerBoots.change")}
          </Button>
        </div>
        {item?.hidden && (
          <p className="flex items-start gap-1 text-xs text-amber-600 dark:text-amber-500">
            <AlertTriangle className="mt-0.5 size-3 shrink-0" />
            <span>{t("equipment.pickedHidden")}</span>
          </p>
        )}
        {notKeeper && (
          <div className="flex items-start gap-2 rounded-md border border-amber-500/40 bg-amber-500/10 p-3 text-sm text-amber-700 dark:text-amber-400">
            <AlertTriangle className="mt-0.5 size-4 shrink-0" />
            <span>{t("playerGloves.notGoalkeeper")}</span>
          </div>
        )}
        {item && <ListedNote kind={kind} item={item} />}
        {kind === "glove" && !notKeeper && (
          <p className="flex items-start gap-1.5 text-xs text-muted-foreground">
            <Info className="mt-0.5 size-3.5 shrink-0" />
            <span>{t("gloves.onlyGoalkeepersRule")}</span>
          </p>
        )}
      </div>
      <PickerDialog<number>
        open={picking}
        onOpenChange={(o) => {
          setPicking(o);
          if (!o) pick.reset();
        }}
        title={tx("pickTitle")}
        description={tx("pickDescription")}
        placeholder={t(
          `${kind === "boot" ? "boots" : kind === "glove" ? "gloves" : "balls"}.search` as MessageKey,
        )}
        query={pick.query}
        onQuery={pick.onQuery}
        groups={groups}
        loading={pick.loading}
        paged={pick.paged}
        empty={t(
          `${kind === "boot" ? "boots" : kind === "glove" ? "gloves" : "balls"}.noneFiltered` as MessageKey,
        )}
        actionLabel={t("playerBoots.pick")}
        onPick={(key) => {
          setField(field, key === values[field] ? null : key);
          setPicking(false);
          pick.reset();
        }}
      />
    </Section>
  );
}
