import type { MatrixDetail, MatrixGroupDraft, MatrixLeaderboard } from "../_schemas/performance";

export const EMOJIS = ["🐯", "🚀", "⚡", "🧠", "🦄", "🐉", "🔥", "🌟", "🦅", "🐺", "🎯", "🧪"];
export const COLORS = ["#ef4444", "#f59e0b", "#10b981", "#3b82f6", "#8b5cf6", "#ec4899", "#14b8a6", "#f97316"];
const MIN_SMALL: Record<number, number> = { 5: 3, 10: 6 };

/** Mirror of the server rule (PRD §6.6) for live feedback while dragging;
 *  the server re-checks on Lock & Start. */
export function layoutIssues(sizes: number[], unassigned: number, size: number, plusOne: boolean): string[] {
  const issues: string[] = [];
  if (unassigned) issues.push(`${unassigned} student${unassigned === 1 ? " is" : "s are"} not in a group yet.`);
  if (!sizes.length) {
    issues.push("Create at least one group.");
    return issues;
  }
  const empty = sizes.filter((s) => s === 0).length;
  if (empty) issues.push(`Remove ${empty} empty group${empty === 1 ? "" : "s"}.`);
  const filled = sizes.filter((s) => s > 0);
  const limit = size + (plusOne ? 1 : 0);
  const over = filled.filter((s) => s > limit);
  if (over.length) issues.push(`${over.length} group(s) have more than ${limit} members.`);
  const bigger = plusOne ? filled.filter((s) => s === size + 1) : [];
  if (bigger.length > 1) issues.push(`Only one group may have ${size + 1} members (${bigger.length} do).`);
  const smaller = filled.filter((s) => s < size);
  if (smaller.length > 1) issues.push(`Only one group may have fewer than ${size} members (${smaller.length} do).`);
  if (smaller.some((s) => s < MIN_SMALL[size])) issues.push(`A smaller group needs at least ${MIN_SMALL[size]} members.`);
  if (smaller.length && bigger.length) issues.push(`Use either one smaller group or one group of ${size + 1}, not both.`);
  return issues;
}

export function pickName(pool: string[], used: string[], rand: () => number = Math.random): string | null {
  const taken = new Set(used.map((u) => u.toLowerCase()));
  const free = pool.filter((n) => !taken.has(n.toLowerCase()));
  return free.length ? free[Math.floor(rand() * free.length)] : null;
}

export function nameError(name: string, others: string[]): string | null {
  const n = name.trim().replace(/\s+/g, " ");
  if (n.length < 3 || n.length > 30) return "3–30 characters";
  if (others.some((o) => o.trim().toLowerCase() === n.toLowerCase())) return "Name already used";
  return null;
}

let seq = 0;
export function newKey(): string {
  seq += 1;
  return `g${Date.now().toString(36)}${seq}`;
}

export function draftFrom(d: MatrixDetail): MatrixGroupDraft[] {
  return d.groups.map((g) => ({
    id: g.id,
    key: g.id,
    name: g.name,
    emoji: g.emoji,
    color: g.color,
    student_ids: g.members.map((m) => m.student_id),
  }));
}

/** Move a student to a group (or back to the pool with groupKey = null). */
export function moveStudent(groups: MatrixGroupDraft[], studentId: string, groupKey: string | null): MatrixGroupDraft[] {
  return groups.map((g) => {
    const without = g.student_ids.filter((s) => s !== studentId);
    return g.key === groupKey ? { ...g, student_ids: [...without, studentId] } : { ...g, student_ids: without };
  });
}

export function movementText(m: number | null): { arrow: string; label: string } {
  if (m === null || m === 0) return { arrow: "–", label: "No change" };
  return m > 0 ? { arrow: `▲${m}`, label: `Up ${m}` } : { arrow: `▼${-m}`, label: `Down ${-m}` };
}

/** Y-axis top for the progress chart: 100 for mode B (%), else the highest
 *  running total rounded up to a friendly step. */
export function progressYMax(lb: Pick<MatrixLeaderboard, "mode" | "rows">): number {
  if (lb.mode === "B") return 100;
  const top = Math.max(0, ...lb.rows.flatMap((r) => (r.progress ?? []).filter((v): v is number => v !== null)));
  if (top <= 0) return 100;
  const step = top > 1000 ? 500 : top > 200 ? 100 : 50;
  return Math.ceil(top / step) * step;
}
