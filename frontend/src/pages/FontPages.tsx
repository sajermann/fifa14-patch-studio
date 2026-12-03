import { EquipmentEditPage } from "@/components/equipment/EquipmentEditPage";
import { FontListPage } from "@/components/equipment/FontListPage";

/** The kit fonts, numbers and names in one list (new in this Studio: the list of the eyes and the hair, with both
 * kinds). */
export function FontsPage() {
  return <FontListPage />;
}

/** One number font (the same edit page as the eyes and the hair). */
export function NumberFontPage() {
  return <EquipmentEditPage kind="numberfont" />;
}

/** One name font (the same edit page as the eyes and the hair). */
export function NameFontPage() {
  return <EquipmentEditPage kind="namefont" />;
}
