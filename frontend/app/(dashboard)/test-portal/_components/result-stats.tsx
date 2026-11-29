"use client";

import type { RankList } from "../_schemas/test-portal";

function round1(n: number): string {
  return Number.isInteger(n) ? String(n) : n.toFixed(1);
}

/**
 * At-a-glance summary above the rank list: who sat, who didn't, and how the
 * appeared students scored. Derived from the rank list — no extra request.
 */
export function ResultStats({ rankList }: { rankList: RankList }) {
  const marks = rankList.ranked.map((r) => r.marks_obtained ?? 0);
  const appeared = marks.length;
  const highest = appeared ? Math.max(...marks) : null;
  const average = appeared ? marks.reduce((a, b) => a + b, 0) / appeared : null;
  const total = rankList.total_marks;

  const tiles: { label: string; value: string; hint?: string; tone?: string }[] = [
    { label: "Appeared", value: String(appeared) },
    {
      label: "Absent",
      value: String(rankList.absentees.length),
      tone: rankList.absentees.length ? "text-destructive" : undefined,
    },
    {
      label: "Highest",
      value: highest == null ? "—" : round1(highest),
      hint: highest == null ? undefined : `/ ${total}`,
    },
    {
      label: "Average",
      value: average == null ? "—" : round1(average),
      hint: average == null || !total ? undefined : `${round1((average / total) * 100)}%`,
    },
    {
      label: "Needs review",
      value: String(rankList.needs_review.length),
      tone: rankList.needs_review.length ? "text-warning" : undefined,
    },
  ];

  return (
    <dl className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-5" aria-label="Result summary">
      {tiles.map((t) => (
        <div key={t.label} className="rounded-lg border px-3 py-2">
          <dt className="text-xs text-muted-foreground">{t.label}</dt>
          <dd className={`text-lg font-semibold tabular-nums ${t.tone ?? ""}`}>
            {t.value}
            {t.hint && (
              <span className="ml-1 text-xs font-normal text-muted-foreground">{t.hint}</span>
            )}
          </dd>
        </div>
      ))}
    </dl>
  );
}
