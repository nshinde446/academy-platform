"use client";

import { useMemo, useState } from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import type { CompiledCell, CompiledResult, CompiledRow } from "../_schemas/performance";
import { fmtDate, marksText } from "./shared";

const PAGE = 100;

function Cell({ c }: { c: CompiledCell }) {
  if (c.state === "OK") return <>{marksText(c.marks)}</>;
  if (c.state === "AB") return <span className="italic text-muted-foreground">AB</span>;
  if (c.state === "NO_MARK") return <span className="italic text-muted-foreground" title="Attended, but no mark for this subject">—*</span>;
  return <span className="text-muted-foreground" title="Not counted — joined the batch after this test">·</span>;
}

/** PRD §4.8: sticky header, top 3 highlighted, AB grey italic, mode badge +
 *  tie-break note, Overall / Subject toggle, paginated for big batches. */
export function CompiledResultView({ result }: { result: CompiledResult }) {
  const [tab, setTab] = useState<string>("overall");
  const [page, setPage] = useState(0);
  const modeA = result.mode === "A";

  const view = useMemo(() => {
    if (tab === "overall") {
      return { rows: result.overall, tests: result.tests.map((t) => ({ id: t.test_id, name: t.name, date: t.date, max: t.max_marks })) };
    }
    const s = result.subjects.find((x) => x.subject === tab)!;
    const byId = new Map(result.tests.map((t) => [t.test_id, t]));
    return {
      rows: s.rows,
      tests: s.tests.map((id) => {
        const t = byId.get(id)!;
        return { id, name: t.name, date: t.date, max: t.subjects.find((x) => x.subject === tab)?.max ?? null };
      }),
    };
  }, [result, tab]);

  const pages = Math.max(1, Math.ceil(view.rows.length / PAGE));
  const rows: CompiledRow[] = view.rows.slice(page * PAGE, page * PAGE + PAGE);
  const firstUnranked = view.rows.findIndex((r) => r.status === "UNRANKED");

  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-2">
        <Badge variant="outline">{result.mode_label}</Badge>
        {result.normalised && <Badge variant="secondary">Different max marks — % weights each test equally</Badge>}
        {result.mode === "B" && result.min_rank_attendance_pct > 0 && (
          <Badge variant="secondary">Ranked only if ≥ {result.min_rank_attendance_pct}% of tests attended</Badge>
        )}
      </div>
      <p className="text-xs text-muted-foreground">
        {result.tie_break}
        {result.priority_subjects.length > 0 && ` Priority subjects: ${result.priority_subjects.join(" › ")}.`}
      </p>
      {result.excluded_tests.length > 0 && (
        <p className="text-xs text-[oklch(0.5_0.13_75)]">
          Left out (nobody attended — results not uploaded): {result.excluded_tests.map((t) => t.name).join(", ")}.
        </p>
      )}

      {result.subjects.length > 0 && (
        <div className="flex flex-wrap gap-1" role="tablist" aria-label="Rank list view">
          {[{ key: "overall", label: "Overall" }, ...result.subjects.map((s) => ({ key: s.subject, label: s.subject }))].map((t) => (
            <Button
              key={t.key}
              role="tab"
              aria-selected={tab === t.key}
              size="sm"
              variant={tab === t.key ? "default" : "secondary"}
              onClick={() => {
                setTab(t.key);
                setPage(0);
              }}
            >
              {t.label}
            </Button>
          ))}
        </div>
      )}

      <div className="max-h-[70vh] overflow-auto rounded-md border">
        <table className="w-full border-collapse text-sm">
          <thead className="sticky top-0 z-10 bg-muted text-xs">
            <tr>
              <th className="px-2 py-2 text-left">Rank</th>
              <th className="sticky left-0 bg-muted px-2 py-2 text-left">Student</th>
              {view.tests.map((t) => (
                <th key={t.id} className="px-2 py-2 text-right font-medium" title={`${t.name} · ${fmtDate(t.date)}`}>
                  <div className="max-w-[110px] truncate">{t.name}</div>
                  <div className="font-normal text-muted-foreground">/{marksText(t.max)}</div>
                </th>
              ))}
              <th className="px-2 py-2 text-right">{modeA ? "Total" : "Total (attended)"}</th>
              <th className="px-2 py-2 text-right">Max</th>
              <th className="px-2 py-2 text-right">{modeA ? "%" : "Average %"}</th>
              <th className="px-2 py-2 text-right">Attended</th>
              <th className="px-2 py-2 text-left">Remarks</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r, i) => {
              const idx = page * PAGE + i;
              const top = r.rank !== null && r.rank <= 3;
              return (
                <tr
                  key={r.student_id}
                  className={`border-t ${top ? "bg-[color-mix(in_oklch,var(--warning)_12%,white)] font-medium" : ""} ${idx === firstUnranked ? "border-t-2 border-t-foreground/30" : ""}`}
                >
                  <td className="px-2 py-1.5 tabular-nums">
                    {r.rank ?? <span className="text-xs text-muted-foreground">Unranked</span>}
                  </td>
                  <td className="sticky left-0 bg-background px-2 py-1.5">
                    {r.name}
                    {r.roll && <span className="ml-1 text-xs font-normal text-muted-foreground">{r.roll}</span>}
                  </td>
                  {r.cells.map((c, j) => (
                    <td key={j} className="px-2 py-1.5 text-right tabular-nums">
                      <Cell c={c} />
                    </td>
                  ))}
                  <td className="px-2 py-1.5 text-right tabular-nums">{marksText(r.total)}</td>
                  <td className="px-2 py-1.5 text-right tabular-nums text-muted-foreground">{marksText(r.max_applicable)}</td>
                  <td className="px-2 py-1.5 text-right tabular-nums">{r.pct === null ? "N/A" : r.pct.toFixed(2)}</td>
                  <td className="px-2 py-1.5 text-right tabular-nums">
                    {r.attended}/{r.conducted}
                  </td>
                  <td className="px-2 py-1.5 text-xs text-muted-foreground">
                    {r.remarks ?? (r.tie_break ? `Tie broken by: ${r.tie_break}` : "")}
                  </td>
                </tr>
              );
            })}
            {rows.length === 0 && (
              <tr>
                <td colSpan={view.tests.length + 7} className="p-6 text-center text-muted-foreground">
                  No students to rank.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
      {pages > 1 && (
        <div className="flex items-center justify-end gap-2 text-xs text-muted-foreground">
          <Button size="sm" variant="secondary" disabled={page === 0} onClick={() => setPage((p) => p - 1)}>
            Previous
          </Button>
          Page {page + 1} of {pages}
          <Button size="sm" variant="secondary" disabled={page >= pages - 1} onClick={() => setPage((p) => p + 1)}>
            Next
          </Button>
        </div>
      )}
      <p className="text-xs text-muted-foreground">
        AB = absent · · = not counted (joined later) · —* = attended without a subject mark. Generated{" "}
        {new Date(result.generated_at).toLocaleString("en-IN")} by {result.generated_by}.
      </p>
    </div>
  );
}
