import { useQuery } from "@tanstack/react-query";
import { Plus, RotateCcw, Trash2, Upload } from "lucide-react";
import { useRef, useState } from "react";
import { api } from "@/api/client";
import type { Equipment, FontColor, KitFonts } from "@/api/types";
import {
  PickerDialog,
  type PickerItem,
} from "@/components/common/PickerDialog";
import { readPicture } from "@/components/common/pictures";
import {
  EquipmentThumb,
  type FontKind,
} from "@/components/equipment/equipment";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
} from "@/components/ui/select";
import { useI18n } from "@/i18n";
import { toast } from "@/lib/notify";
import { cn } from "@/lib/utils";
import { useToken } from "@/state/queries";

// The fonts of the kits (new in this Studio; backend f14mod.fontitems). A number font is a set of files, one per color
// code of the game (0 to 19): the digits are already painted, the game does not recolor them. So what the screens show
// is always the color each file really has, never the code's usual one.

/** The color codes of the game. */
const FONT_COLORS = Array.from({ length: 20 }, (_, i) => i);

/** A color of a number font, as its digits really are (a file the app cannot read, or not saved yet: crossed out). */
export function Swatch({
  rgb,
  className,
  title,
}: {
  rgb: number[] | null | undefined;
  className?: string;
  title?: string;
}) {
  return (
    <span
      title={title}
      className={cn(
        "inline-block size-3.5 shrink-0 rounded-sm border",
        className,
      )}
      style={{
        background: rgb
          ? `rgb(${rgb.join(",")})`
          : "linear-gradient(to top right, transparent 45%, gray 45%, gray 55%, transparent 55%)",
      }}
    />
  );
}

/** Digits the game does not find in a number file: it shows the shirt without them (so do the previews). */
export function MissingDigits({ digits }: { digits?: number[] }) {
  const { t } = useI18n();
  if (!digits?.length) return null;
  return (
    <p className="text-xs text-destructive">
      {digits.length === 10
        ? t("numberfonts.missingAll")
        : t("numberfonts.missingSome", { digits: digits.join(", ") })}
    </p>
  );
}

/** The colors a number font has (the list's column). */
export function FontSwatches({ colors }: { colors: FontColor[] }) {
  const { t } = useI18n();
  if (!colors.length) return <span>—</span>;
  return (
    <span className="flex w-40 flex-wrap gap-0.5">
      {colors.map((c) => (
        <Swatch
          key={c.color}
          rgb={c.rgb}
          title={t("kit.numberColor", { n: c.color })}
        />
      ))}
    </span>
  );
}

/** The color code in a number file's name (kitnumbers_<font>_<color>.rx3), else null. */
function colorOfFile(name: string): number | null {
  const found = /_(\d+)\.rx3$/i.exec(name);
  const color = found ? Number(found[1]) : NaN;
  return FONT_COLORS.includes(color) ? color : null;
}

/** The files of a number font: one line per color code (the game's and the project's, and the ones just chosen), each
 * with its color, how many kits show it and Replace / Remove. */
export function FontColorFiles({
  item,
  pending,
  removed,
  onChange,
}: {
  item: Equipment;
  /** {color code: file chosen and not saved yet (base64)} */
  pending: Record<number, string>;
  /** names of the saved files to drop */
  removed: string[];
  onChange: (pending: Record<number, string>, removed: string[]) => void;
}) {
  const { t } = useI18n();
  const input = useRef<HTMLInputElement>(null);
  // where the files picked next go: one color, or (null) each where its name says, else the first free
  const target = useRef<number | null>(null);
  const saved = item.colors ?? [];
  const codes = [
    ...new Set([
      ...saved.map((c) => c.color),
      ...Object.keys(pending).map(Number),
    ]),
  ].sort((a, b) => a - b);
  const free = FONT_COLORS.filter((c) => !codes.includes(c));
  const choose = (color: number | null) => {
    target.current = color;
    input.current?.click();
  };
  const add = async (files: File[]) => {
    const next = { ...pending };
    const gone = new Set(removed);
    let full = 0;
    for (const file of files) {
      const color =
        target.current ??
        colorOfFile(file.name) ??
        free.find((c) => !next[c]) ??
        null;
      if (color === null) {
        full++;
        continue;
      }
      try {
        next[color] = await readPicture(file);
        gone.delete(String(color));
      } catch (e) {
        toast.error((e as Error).message);
      }
    }
    if (full) toast.warning(t("numberfonts.colorsFull", { count: full }));
    onChange(next, [...gone]);
  };
  const without = (color: number) =>
    Object.fromEntries(
      Object.entries(pending).filter(([c]) => Number(c) !== color),
    );
  return (
    <div className="space-y-3">
      <input
        ref={input}
        type="file"
        accept=".rx3"
        multiple
        className="hidden"
        onChange={(e) => {
          const files = [...(e.target.files ?? [])];
          e.target.value = "";
          if (files.length)
            void add(target.current === null ? files : files.slice(0, 1));
        }}
      />
      {codes.length > 0 && (
        <ul className="divide-y rounded-md border">
          {codes.map((color) => {
            const c = saved.find((x) => x.color === color);
            const chosen = !!pending[color];
            const out = !chosen && removed.includes(String(color));
            const back = !chosen && !!c?.in_game; // the game has its own file under this one
            return (
              <li
                key={color}
                className="flex flex-wrap items-center gap-2 px-3 py-1.5 text-sm"
              >
                <Swatch
                  rgb={chosen ? null : c?.rgb}
                  className="size-5"
                  title={!chosen && c?.rgb ? c.rgb.join(", ") : undefined}
                />
                {chosen && !c ? (
                  <Select
                    value={String(color)}
                    onValueChange={(v) =>
                      onChange(
                        { ...without(color), [Number(v)]: pending[color] },
                        removed,
                      )
                    }
                  >
                    <SelectTrigger size="sm" className="w-24">
                      {t("kit.numberColor", { n: color })}
                    </SelectTrigger>
                    <SelectContent>
                      {[color, ...free]
                        .sort((a, b) => a - b)
                        .map((n) => (
                          <SelectItem key={n} value={String(n)}>
                            {t("kit.numberColor", { n })}
                          </SelectItem>
                        ))}
                    </SelectContent>
                  </Select>
                ) : (
                  <span className="w-14 font-medium">
                    {t("kit.numberColor", { n: color })}
                  </span>
                )}
                <span
                  className={cn(
                    "min-w-0 flex-1 text-xs",
                    chosen || out
                      ? "text-amber-600 dark:text-amber-400"
                      : "text-muted-foreground",
                  )}
                >
                  {chosen
                    ? t("equipment.filePending")
                    : out
                      ? t(
                          back
                            ? "numberfonts.backPending"
                            : "numberfonts.removePending",
                        )
                      : [
                          t(c?.own ? "boots.fileSent" : "numberfonts.gameFile"),
                          ...(c?.kits
                            ? [t("numberfonts.kits", { count: c.kits })]
                            : []),
                        ].join(" · ")}
                </span>
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => choose(color)}
                >
                  <Upload /> {t("boots.fileReplace")}
                </Button>
                {out ? (
                  <Button
                    variant="ghost"
                    size="sm"
                    onClick={() =>
                      onChange(
                        pending,
                        removed.filter((r) => r !== String(color)),
                      )
                    }
                  >
                    {t("numberfonts.keep")}
                  </Button>
                ) : (
                  (chosen || c?.own) && (
                    <Button
                      variant="ghost"
                      size="icon-sm"
                      title={t(
                        back ? "numberfonts.gameFileBack" : "common.remove",
                      )}
                      onClick={() =>
                        chosen
                          ? onChange(without(color), removed)
                          : onChange(pending, [...removed, String(color)])
                      }
                    >
                      {back ? <RotateCcw /> : <Trash2 />}
                    </Button>
                  )
                )}
              </li>
            );
          })}
        </ul>
      )}
      <Button
        variant="outline"
        size="sm"
        disabled={!free.length}
        onClick={() => choose(null)}
      >
        <Plus /> {t("numberfonts.addColors")}
      </Button>
      <p className="text-xs text-muted-foreground">
        {t("numberfonts.addColorsHint")}
      </p>
    </div>
  );
}

/** How a font looks (its saved files): the ten digits in each color, or a text written in it. */
export function FontPreview({
  kind,
  item,
  empty,
}: {
  kind: FontKind;
  item: Equipment;
  empty?: string;
}) {
  const { t } = useI18n();
  const [text, setText] = useState("");
  const sample = (query: string) =>
    `/api/equipment/${kind}/${item.code}/sample.png?${query}&v=${item.version}`;
  if (empty)
    return (
      <div className="flex size-full items-center justify-center p-6 text-center text-sm text-muted-foreground">
        {empty}
      </div>
    );
  if (kind === "numberfont")
    return (
      <ul className="size-full space-y-2 overflow-auto p-4">
        {(item.colors ?? []).map((c) => (
          <li key={c.color} className="flex items-center gap-3">
            <span className="flex w-20 shrink-0 items-center gap-1.5 text-xs text-muted-foreground">
              <Swatch rgb={c.rgb} /> {t("kit.numberColor", { n: c.color })}
            </span>
            <div className="max-w-lg min-w-0 flex-1 space-y-1">
              <img
                src={sample(`color=${c.color}`)}
                alt=""
                className="aspect-[960/112] w-full rounded-md"
              />
              <MissingDigits digits={c.missing} />
            </div>
          </li>
        ))}
      </ul>
    );
  const lines = text.trim()
    ? [text.trim()]
    : ["ABCDEFGHIJKLM", "NOPQRSTUVWXYZ", "ÁÃÇÉÑÖÜ", "abcdefghijklm"];
  return (
    <div className="flex size-full flex-col gap-3 p-4">
      <Input
        value={text}
        maxLength={40}
        placeholder={t("namefonts.sampleText")}
        onChange={(e) => setText(e.target.value)}
      />
      <div className="flex min-h-0 flex-1 flex-col items-center justify-center gap-2 overflow-auto rounded-md bg-[rgb(38,42,48)] p-2">
        {lines.map((line) => (
          <img
            key={line}
            src={sample(`text=${encodeURIComponent(line)}`)}
            alt={line}
            className="max-h-16 max-w-full object-contain"
          />
        ))}
      </div>
    </div>
  );
}

/** The fonts a kit may show (the game's and the project's); read again when one changes. */
export function useKitFonts() {
  const token = useToken();
  return useQuery({
    queryKey: ["kit-fonts", token],
    queryFn: api.kitFonts,
    enabled: !!token,
  }).data;
}

/** How different two colors look ("redmean": close enough to the eye to tell which of a few is the closest). */
function apart(a: number[], b: number[]) {
  const r = (a[0] + b[0]) / 2;
  const [dr, dg, db] = [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
  return Math.sqrt(
    (2 + r / 256) * dr * dr + 4 * dg * dg + (2 + (255 - r) / 256) * db * db,
  );
}
const SAME_COLOR = 60; // under it, the eye takes both for the same color

/** The color a kit's number shows now: its file's, else the code's usual one. */
const inkOf = (fonts: KitFonts | undefined, font: number, color: number) =>
  fonts?.inks[font]?.[color] ??
  fonts?.colors.find((c) => c.id === color)?.rgb ??
  null;

/** The color of a kit's number: the ones its font has, each as its digits really are. */
export function NumberColorSelect({
  font,
  value,
  fonts,
  onChange,
}: {
  font: number;
  value: number;
  fonts: KitFonts | undefined;
  onChange: (color: number) => void;
}) {
  const { t } = useI18n();
  const has = fonts?.number[font] ?? [];
  const ids = has.includes(value)
    ? has
    : [...has, value].sort((a, b) => a - b);
  const label = (n: number) => (
    <span className="flex items-center gap-2">
      <Swatch rgb={inkOf(fonts, font, n)} /> {t("kit.numberColor", { n })}
    </span>
  );
  return (
    <div className="space-y-1">
      <Select value={String(value)} onValueChange={(v) => onChange(Number(v))}>
        <SelectTrigger className="w-full">{label(value)}</SelectTrigger>
        <SelectContent>
          {ids.map((n) => (
            <SelectItem key={n} value={String(n)}>
              {label(n)}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
      {fonts && !has.includes(value) && (
        <p className="text-xs text-amber-600 dark:text-amber-400">
          {t("kit.numberColorMissing")}
        </p>
      )}
      <MissingDigits digits={fonts?.missing[font]?.[value]} />
    </div>
  );
}

/** The font of a kit's number or name, picked from the game's and the project's with a picture of each. A number font
 * keeps the kit's color: the fonts that have it come first, and the color code follows the font picked. */
export function KitFontPicker({
  kind,
  value,
  color,
  fonts,
  onChange,
}: {
  kind: FontKind;
  value: number;
  /** a number font: the color code it shows now */
  color?: number;
  fonts: KitFonts | undefined;
  onChange: (font: number, color?: number) => void;
}) {
  const { t } = useI18n();
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const number = kind === "numberfont";
  const thumb = (id: number) => (
    <EquipmentThumb
      kind={kind}
      item={{ code: id, picture: null, version: fonts?.stamp ?? 0 }}
    />
  );
  const ink = number ? inkOf(fonts, value, color ?? 0) : null;
  /** the color code of a font closest to the kit's color */
  const closest = (id: number) => {
    let best: { color: number; far: number } | null = null;
    for (const c of fonts?.number[id] ?? []) {
      const rgb = fonts?.inks[id]?.[c];
      const far = rgb && ink ? apart(rgb, ink) : c === color ? 0 : 1000;
      if (!best || far < best.far) best = { color: c, far };
    }
    return best;
  };
  const known = number
    ? Object.keys(fonts?.number ?? {}).map((id) => ({
        id: Number(id),
        name: fonts?.number_names[id] ?? null,
        is_new: !!fonts?.number_new.includes(Number(id)),
      }))
    : (fonts?.name ?? []);
  const titleOf = (id: number) => {
    const name = known.find((f) => f.id === id)?.name;
    return name ? `${id} · ${name}` : String(id);
  };
  const q = query.trim().toLowerCase();
  const found = open
    ? known
        .filter(
          (f) =>
            !q ||
            String(f.id) === q ||
            (f.name ?? "").toLowerCase().includes(q),
        )
        .map((f) => ({ ...f, near: number ? closest(f.id) : null }))
        .sort(
          (a, b) =>
            Number((a.near?.far ?? 0) > SAME_COLOR) -
              Number((b.near?.far ?? 0) > SAME_COLOR) || a.id - b.id,
        )
    : [];
  const entry = (f: (typeof found)[number]): PickerItem<number> => ({
    key: f.id,
    icon: thumb(f.id),
    title: titleOf(f.id),
    subtitle: f.near ? (
      <span className="flex items-center gap-1.5">
        <Swatch rgb={fonts?.inks[f.id]?.[f.near.color]} />
        {t(
          f.near.far <= SAME_COLOR ? "kit.fontSameColor" : "kit.fontOtherColor",
          { n: f.near.color },
        )}
      </span>
    ) : undefined,
  });
  return (
    <>
      <Button
        variant="outline"
        className="w-full justify-start gap-2 px-2 font-normal"
        onClick={() => {
          setQuery("");
          setOpen(true);
        }}
      >
        {thumb(value)}
        <span className="truncate">{titleOf(value)}</span>
      </Button>
      <PickerDialog<number>
        open={open}
        onOpenChange={setOpen}
        title={t(number ? "kit.pickNumberFont" : "kit.pickNameFont")}
        description={t(
          number ? "kit.pickNumberFontHint" : "kit.pickNameFontHint",
        )}
        placeholder={t("numberfonts.search")}
        query={query}
        onQuery={setQuery}
        groups={[
          {
            label: t("fonts.groupNew"),
            items: found.filter((f) => f.is_new).map(entry),
          },
          {
            label: t("fonts.groupOriginal"),
            items: found.filter((f) => !f.is_new).map(entry),
          },
        ]}
        loading={!fonts}
        empty={t("fonts.noneFiltered")}
        actionLabel={t("playerBoots.pick")}
        onPick={(id) => {
          onChange(id, number ? (closest(id)?.color ?? color) : undefined);
          setOpen(false);
        }}
      />
    </>
  );
}
