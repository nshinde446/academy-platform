/** Teacher Star System — automatic award (DOC-20261212 §6). Mirrors
 * backend ``teacher_portal/services/star_rules.item_stars`` so the live total
 * the teacher sees matches what the server stores. */

export type FilledBy = "TEACHER" | "SYSTEM" | "APPROVER";

export interface StarItem {
  id: string;
  name: string;
  input_type: string;
  options: string[];
  star_value?: number;
  filled_by?: FilledBy;
}

export interface StarCategory {
  id: string;
  name: string;
  is_deduction: boolean;
  items: StarItem[];
}

/** Stars one item's value is worth: a count × the item's stars, Yes / Done =
 * the stars once, Partially Done = half, anything else 0. */
export function itemStars(starValue: number | null | undefined, value: string | null | undefined): number {
  const sv = Number(starValue ?? 0);
  if (!sv || value == null || value === "") return 0;
  const n = Number(value.trim().replace(/\+$/, ""));
  if (!Number.isNaN(n)) return n * sv;
  const v = value.trim().toLowerCase();
  if (v === "yes" || v === "done") return sv;
  if (v === "partially done") return sv / 2;
  return 0;
}

export interface StarTotals {
  earned: number;
  deducted: number;
  total: number;
}

export function starTotals(categories: StarCategory[], values: Record<string, string | undefined>): StarTotals {
  let earned = 0;
  let deducted = 0;
  for (const c of categories) {
    for (const it of c.items) {
      const s = itemStars(it.star_value, values[it.id]);
      if (s > 0) earned += s;
      else deducted += s;
    }
  }
  const r = (x: number) => Math.round(x * 10) / 10;
  return { earned: r(earned), deducted: r(deducted), total: r(earned + deducted) };
}

/** "+2 each" / "+5" / "−1 each" / "−2" — the rule shown beside an item. */
export function starRule(it: StarItem): string {
  const sv = Number(it.star_value ?? 0);
  if (!sv) return "";
  const sign = sv > 0 ? "+" : "−";
  const each = it.options.some((o) => /^\d/.test(o)) ? " each" : "";
  return `${sign}${Math.abs(sv)}${each}`;
}

export function fmtStars(n: number): string {
  if (n > 0) return `+${n}`;
  if (n < 0) return `−${Math.abs(n)}`;
  return "0";
}
