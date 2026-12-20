import { useQuery } from "@tanstack/react-query";
import {
  AlertTriangle,
  CaseSensitive,
  Eye,
  Footprints,
  Hand,
  Hash,
  LoaderCircle,
  Scissors,
  Smile,
  Upload,
  Volleyball,
} from "lucide-react";
import { useRef, useState, type ReactNode } from "react";
import { api } from "@/api/client";
import type { Equipment, EquipmentKind, PatchLimit } from "@/api/types";
import { ZoomDialog } from "@/components/common/pictures";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import { useI18n, type MessageKey } from "@/i18n";
import { cn } from "@/lib/utils";
import { useToken } from "@/state/queries";

/** What changes between boots, gloves, balls, generic eyes and generic hair on the screens (the Street Studio's three
 * pages: BootsPage, GlovesPage, BallsPage and their edit pages; the eyes and the hair are new in this Studio: the same
 * pages; so are the kit fonts, numbers and names, which share one list: FontsPage). `t` = the prefix of their texts;
 * `nav` = their page's name; `item` = the path of one, when it is not under its list's. */
export const KINDS: Record<
  EquipmentKind,
  {
    t:
      | "boots"
      | "gloves"
      | "balls"
      | "eyes"
      | "hair"
      | "numberfonts"
      | "namefonts"
      | "beards";
    nav: MessageKey;
    path: string;
    item?: string;
    icon: typeof Footprints;
    thumb: string;
  }
> = {
  boot: {
    t: "boots",
    nav: "nav.boots",
    path: "/boots",
    icon: Footprints,
    thumb: "h-7 w-14",
  },
  glove: {
    t: "gloves",
    nav: "nav.gloves",
    path: "/gloves",
    icon: Hand,
    thumb: "size-8",
  },
  ball: {
    t: "balls",
    nav: "nav.balls",
    path: "/balls",
    icon: Volleyball,
    thumb: "size-8",
  },
  eyes: {
    t: "eyes",
    nav: "nav.eyes",
    path: "/eyes",
    icon: Eye,
    thumb: "size-8 rounded-full",
  },
  hair: {
    t: "hair",
    nav: "nav.hair",
    path: "/hair",
    icon: Scissors,
    thumb: "size-8",
  },
  beard: {
    t: "beards",
    nav: "nav.beards",
    path: "/beards",
    icon: Smile,
    thumb: "size-8",
  },
  numberfont: {
    t: "numberfonts",
    nav: "nav.fonts",
    path: "/fonts",
    item: "/fonts/number",
    icon: Hash,
    thumb: "h-7 w-14",
  },
  namefont: {
    t: "namefonts",
    nav: "nav.fonts",
    path: "/fonts",
    item: "/fonts/name",
    icon: CaseSensitive,
    thumb: "h-7 w-14",
  },
};

/** The fonts of the kits: the numbers (a file per color) and the names (a .ttf). */
export type FontKind = "numberfont" | "namefont";
export const isFont = (kind: EquipmentKind): kind is FontKind =>
  kind === "numberfont" || kind === "namefont";

/** Kinds only an import brings (a beard is hundreds of skins, one per eyebrow, sideburns, beard color, skin type and
 * tone): no new item and no files on their screens. */
export const IMPORT_ONLY: EquipmentKind[] = ["beard"];

/** Kinds the user gives only a texture (a glove wears the game's one glove mesh; the eyes have no model). */
export const TEXTURE_ONLY: EquipmentKind[] = ["glove", "eyes"];

/** A text of the kind's own set (boots.*, gloves.*, balls.*). */
export function useKindText(kind: EquipmentKind) {
  const { t } = useI18n();
  const prefix = KINDS[kind].t;
  return (key: string, vars?: Record<string, string | number>) =>
    t(`${prefix}.${key}` as MessageKey, vars);
}

export const equipmentPath = (kind: EquipmentKind, code: number) =>
  `${KINDS[kind].item ?? KINDS[kind].path}/${code}`;

/** The shown name: the user's, else the game's own name, else the game's item by its code (as the Street Studio:
 * "Original <code>"). */
export function useEquipmentName() {
  const { t } = useI18n();
  return (item: Pick<Equipment, "name" | "code" | "is_new" | "game_name">) =>
    item.name.trim() ||
    (item.is_new
      ? t("common.unnamed")
      : item.game_name || `Original ${item.code}`);
}

export function useEquipmentList(kind: EquipmentKind) {
  const token = useToken();
  return useQuery({
    queryKey: ["equipment", kind, token],
    queryFn: () => api.equipmentList(kind),
    enabled: !!token,
  });
}

/** The warnings of an item (files missing, a new glove the game's editor does not list, a hair without its hair seen
 * from afar). */
export function useEquipmentWarnings() {
  const { t } = useI18n();
  return (
    item: Pick<Equipment, "is_new" | "complete" | "listed" | "lod_missing">,
  ) => [
    ...(item.is_new && !item.complete
      ? [t("equipment.missingFilesWarning")]
      : []),
    ...(item.lod_missing && (item.is_new ? item.complete : true)
      ? [t("hair.lodMissingWarning")]
      : []),
    ...(!item.listed ? [t("gloves.notListedHint")] : []),
  ];
}

/** The warning mark of the other screens (EntityIssues): the icon and how many, the texts in a tooltip. */
export function EquipmentWarnings({ warnings }: { warnings: string[] }) {
  if (!warnings.length) return null;
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <span className="inline-flex cursor-help items-center gap-1 text-xs text-amber-600 dark:text-amber-500">
          <AlertTriangle className="size-3" /> {warnings.length}
        </span>
      </TooltipTrigger>
      <TooltipContent className="max-w-sm">
        <ul className="list-disc space-y-1 pl-4">
          {warnings.map((w) => (
            <li key={w}>{w}</li>
          ))}
        </ul>
      </TooltipContent>
    </Tooltip>
  );
}

/** Revision of how the server reads an item's model (drawn pictures and the 3D preview): raised when that changes,
 * so the browser does not keep the old ones (cached for a year per item version). */
export const MODEL_REVISION = 2;

export const equipmentPictureUrl = (
  kind: EquipmentKind,
  code: number,
  version: number | null | undefined,
) =>
  `/api/equipment/${kind}/${code}/picture.png?v=${version ?? 0}&r=${MODEL_REVISION}`;

/** List picture of a boot, glove or ball: the user's picture, else drawn from its files (the project's or the
 * game's) by the backend (the Street Studio's BootThumb / GloveThumb / BallThumb). */
export function EquipmentThumb({
  kind,
  item,
  code,
  className,
  pictureUrl,
  zoomLabel,
}: {
  kind: EquipmentKind;
  item?: Pick<Equipment, "code" | "picture" | "version">;
  code?: number;
  className?: string;
  pictureUrl?: string | null;
  zoomLabel?: string;
}) {
  const Icon = KINDS[kind].icon;
  const c = item?.code ?? code;
  const savedUrl =
    c != null
      ? equipmentPictureUrl(kind, c, item ? (item.picture ?? item.version) : 0)
      : undefined;
  const src = pictureUrl === undefined ? savedUrl : pictureUrl;
  const [failed, setFailed] = useState<string>();
  const hasPicture = !!src && failed !== src;
  const thumb = (
    <span
      className={cn(
        "inline-flex shrink-0 items-center justify-center overflow-hidden rounded bg-muted",
        KINDS[kind].thumb,
        className,
      )}
    >
      {hasPicture ? (
        <img
          src={src}
          alt=""
          loading="lazy"
          className="size-full object-contain"
          onError={() => setFailed(src)}
        />
      ) : (
        <Icon className="size-4 text-muted-foreground/60" />
      )}
    </span>
  );
  return hasPicture && zoomLabel ? (
    <ZoomDialog src={src} alt={zoomLabel} trigger={thumb} />
  ) : thumb;
}

/** One file of the item (the Street Studio's FileField): sent or not, with its Send/Replace button. */
export function FileField({
  label,
  hint,
  has,
  pending,
  fallback,
  onPick,
  extra,
  accept = ".rx3",
}: {
  label: string;
  hint: string;
  has: boolean;
  pending?: boolean;
  fallback?: string;
  onPick: (file: File) => Promise<void>;
  extra?: ReactNode;
  accept?: string;
}) {
  const { t } = useI18n();
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  return (
    <div className="space-y-1.5">
      <Label>{label}</Label>
      <div className="flex flex-wrap items-center gap-2">
        <span
          className={
            has || pending ? "text-sm" : "text-sm text-muted-foreground"
          }
        >
          {pending
            ? t("equipment.filePending")
            : has
              ? t("boots.fileSent")
              : (fallback ?? t("boots.fileMissing"))}
        </span>
        <input
          ref={input}
          type="file"
          accept={accept}
          className="hidden"
          onChange={(e) => {
            const file = e.target.files?.[0];
            e.target.value = "";
            if (!file) return;
            setBusy(true);
            onPick(file).finally(() => setBusy(false));
          }}
        />
        <Button
          variant="outline"
          size="sm"
          disabled={busy}
          onClick={() => input.current?.click()}
        >
          {busy ? <LoaderCircle className="animate-spin" /> : <Upload />}{" "}
          {has || pending ? t("boots.fileReplace") : t("boots.fileSend")}
        </Button>
        {extra}
      </div>
      <p className="text-xs text-muted-foreground">{hint}</p>
    </div>
  );
}

/** How many of a limited kind's items go in the patch ("No patch: 1/1"), red when some are left out by the limit
 * (the build dialog then asks what to do; new in this Studio, f14mod.patchlimits). */
export function PatchLimitCount({ limit }: { limit: PatchLimit }) {
  const { t } = useI18n();
  // the number fonts: what is counted is the files, one per color
  const byColor = limit.rule === "color";
  const over = byColor ? (limit.over_files ?? 0) : limit.over.length;
  const used = byColor ? (limit.files ?? 0) : limit.fits.length + over;
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <span
          className={cn(
            "cursor-help text-sm tabular-nums",
            over ? "font-medium text-destructive" : "text-muted-foreground",
          )}
        >
          {t(
            byColor
              ? "patchLimit.countNumbers"
              : limit.kind === "namefont"
                ? "patchLimit.countNames"
                : "patchLimit.count",
            { used, capacity: limit.capacity },
          )}
        </span>
      </TooltipTrigger>
      <TooltipContent className="max-w-sm">
        {over
          ? t(
              byColor
                ? "patchLimit.overHintNumbers"
                : limit.rule === "nearest"
                  ? "patchLimit.overHintNearest"
                  : "patchLimit.overHint",
              {
                count: over,
                capacity: limit.capacity,
                off: limit.color_off ?? 0,
              },
            )
          : t(byColor ? "patchLimit.hintNumbers" : "patchLimit.hint", {
              capacity: limit.capacity,
            })}
      </TooltipContent>
    </Tooltip>
  );
}

/** The mark of an item the patch's limit leaves out (`substitute`: the game's closest item it would become, the
 * hair). */
export function OverLimitBadge({
  substitute,
  kind,
}: { substitute?: number | null; kind?: EquipmentKind } = {}) {
  const { t } = useI18n();
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <span className="inline-flex shrink-0 cursor-help items-center gap-1 whitespace-nowrap rounded-md border border-destructive/50 px-1.5 py-0.5 text-xs text-destructive">
          <AlertTriangle className="size-3" /> {t("patchLimit.badge")}
        </span>
      </TooltipTrigger>
      <TooltipContent className="max-w-sm">
        {kind === "numberfont"
          ? t("patchLimit.badgeHintNumbers")
          : substitute != null
          ? t("patchLimit.badgeHintNearest", { substitute })
          : t("patchLimit.badgeHint")}
      </TooltipContent>
    </Tooltip>
  );
}
