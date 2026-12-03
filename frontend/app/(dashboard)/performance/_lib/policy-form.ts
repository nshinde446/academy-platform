// Pure helpers for the Performance rules form (unit-tested).

export function parseSubjects(text: string): string[] {
  return text
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);
}

export function validatePolicyForm(f: { min: string; thresholds: Record<string, string> }): string | null {
  const nums = [f.min, ...Object.values(f.thresholds)];
  for (const n of nums) {
    if (n === "") continue;
    const v = Number(n);
    if (!Number.isFinite(v) || v < 0 || v > 100) return "Every number must be between 0 and 100.";
  }
  const hi = Number(f.thresholds.attendance_high);
  const med = Number(f.thresholds.attendance_medium);
  if (f.thresholds.attendance_high !== "" && f.thresholds.attendance_medium !== "" && med > hi)
    return "Attendance Medium must not be above High.";
  return null;
}
