import type { PickerTest } from "../_schemas/performance";

/** Live picker summary, e.g. "4 tests, 400 marks" (PRD §4.8). */
export function selectionSummary(tests: PickerTest[], selected: Set<string>): { count: number; marks: number; text: string } {
  const chosen = tests.filter((t) => selected.has(t.test_id));
  const marks = chosen.reduce((s, t) => s + t.max_marks, 0);
  const m = Number.isInteger(marks) ? String(marks) : marks.toFixed(1);
  return { count: chosen.length, marks, text: `${chosen.length} test${chosen.length === 1 ? "" : "s"}, ${m} marks` };
}

/** Why Generate is disabled, or null when the selection is valid. */
export function selectionError(count: number): string | null {
  if (count === 0) return "Tick the tests to combine.";
  if (count === 1) return "Pick at least 2 tests — for a single test use its own rank list in the Test Portal.";
  return null;
}

export function defaultListName(batchName: string, from: string): string {
  if (!batchName) return "";
  const d = new Date(`${from}T00:00:00`);
  const month = Number.isNaN(d.getTime()) ? "" : d.toLocaleDateString("en-IN", { month: "long", year: "numeric" });
  return month ? `${batchName} - ${month}` : batchName;
}
