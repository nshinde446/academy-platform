"use client";

import { Fragment, useState } from "react";
import { ChevronDown, ChevronRight } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import type { MatrixLeaderboard, MatrixRow } from "../_schemas/performance";
import { movementText, progressYMax } from "../_lib/matrix";
import { LineChart } from "./charts";
import { marksText, shortDate } from "./shared";

function scoreText(lb: MatrixLeaderboard, r: MatrixRow) {
  return lb.mode === "B" ? `${r.score.toFixed(2)}%` : marksText(r.score);
}

function Podium({ lb }: { lb: MatrixLeaderboard }) {
  const top = lb.rows.filter((r) => r.rank !== null && r.rank <= 3).slice(0, 3);
  if (!top.length || !lb.tests.length) return null;
  // classic podium order: 2nd, 1st, 3rd
  const order = [top[1], top[0], top[2]].filter(Boolean) as MatrixRow[];
  const height: Record<number, string> = { 1: "h-28", 2: "h-20", 3: "h-14" };
  return (
    <div className="flex items-end justify-center gap-3 pt-2" aria-label="Top three groups">
      {order.map((r) => (
        <div key={r.group_id} className="flex w-32 flex-col items-center gap-1 text-center sm:w-40">
          <span className="text-3xl" aria-hidden>
            {r.emoji ?? "🏅"}
          </span>
          <span className="line-clamp-2 text-sm font-semibold">{r.name}</span>
          <span className="text-xs tabular-nums text-muted-foreground">{scoreText(lb, r)}</span>
          <div
            className={`flex w-full items-start justify-center rounded-t-md pt-1 text-lg font-bold text-white ${height[r.rank ?? 3] ?? "h-14"}`}
            style={{ background: r.color ?? "#64748b" }}
          >
            {r.rank}
          </div>
        </div>
      ))}
    </div>
  );
}

function Participation({ r, min }: { r: MatrixRow; min: number | null }) {
  const pct = r.participation_pct ?? 0;
  return (
    <div className="flex min-w-[110px] flex-col gap-0.5">
      <span className="text-xs tabular-nums">
        {r.attended_slots}/{r.total_slots} ({pct.toFixed(0)}%)
      </span>
      {min !== null && (
        <div className="relative h-1.5 w-full rounded bg-muted" aria-hidden>
          <div className={`h-1.5 rounded ${pct >= min ? "bg-[var(--success)]" : "bg-destructive"}`} style={{ width: `${Math.min(100, pct)}%` }} />
          <div className="absolute top-[-2px] h-2.5 w-px bg-foreground" style={{ left: `${min}%` }} title={`Minimum ${min}%`} />
        </div>
      )}
    </div>
  );
}

function Detail({ lb, r }: { lb: MatrixLeaderboard; r: MatrixRow }) {
  return (
    <div className="overflow-x-auto p-2">
      <table className="w-full text-xs">
        <thead>
          <tr className="text-muted-foreground">
            <th className="px-2 py-1 text-left">Member</th>
            {lb.tests.map((t) => (
              <th key={t.test_id} className="px-2 py-1 text-right font-normal" title={t.name}>
                {shortDate(t.date) || t.name} <span className="opacity-70">/{marksText(t.max_marks)}</span>
              </th>
            ))}
            <th className="px-2 py-1 text-right">{lb.mode === "B" ? "Avg %" : "Total"}</th>
          </tr>
        </thead>
        <tbody>
          {r.members.map((m) => (
            <tr key={m.student_id} className="border-t">
              <td className="px-2 py-1">
                {m.name}
                {m.roll && <span className="ml-1 text-muted-foreground">{m.roll}</span>}
                {m.counts_from && <Badge variant="outline" className="ml-1">joined late</Badge>}
                {m.left_on && <Badge variant="outline" className="ml-1">left</Badge>}
              </td>
              {m.cells.map((c, i) => (
                <td key={i} className="px-2 py-1 text-right tabular-nums">
                  {c.state === "OK" ? marksText(c.marks) : c.state === "AB" ? <span className="italic text-muted-foreground">AB</span> : <span className="text-muted-foreground">·</span>}
                </td>
              ))}
              <td className="px-2 py-1 text-right tabular-nums">{lb.mode === "B" ? (m.pct === null ? "N/A" : `${m.pct.toFixed(2)}%`) : marksText(m.total)}</td>
            </tr>
          ))}
          <tr className="border-t font-medium">
            <td className="px-2 py-1">Group score per test</td>
            {r.per_test.map((s, i) => (
              <td key={i} className="px-2 py-1 text-right tabular-nums">
                {s === null ? "—" : lb.mode === "B" ? `${s.toFixed(1)}%` : marksText(s)}
              </td>
            ))}
            <td className="px-2 py-1 text-right tabular-nums">{scoreText(lb, r)}</td>
          </tr>
        </tbody>
      </table>
    </div>
  );
}

export function MatrixLeaderboardView({ lb }: { lb: MatrixLeaderboard }) {
  const [open, setOpen] = useState<string | null>(null);
  if (!lb.rows.length) return <p className="text-sm text-muted-foreground">No groups yet.</p>;
  return (
    <div className="flex flex-col gap-4">
      {lb.tests.length === 0 ? (
        <p className="rounded-md border border-dashed p-4 text-center text-sm text-muted-foreground">
          No test results in the competition period yet — the leaderboard fills in as tests are uploaded.
        </p>
      ) : (
        <Podium lb={lb} />
      )}
      <div className="overflow-x-auto rounded-md border">
        <table className="w-full text-sm">
          <thead className="bg-muted text-xs">
            <tr>
              <th className="px-2 py-2 text-left">Rank</th>
              <th className="px-2 py-2 text-left">Group</th>
              <th className="px-2 py-2 text-right">{lb.mode === "B" ? "Score %" : "Total"}</th>
              <th className="hidden px-2 py-2 text-right sm:table-cell">{lb.mode === "B" ? "Marks" : "% of max"}</th>
              <th className="px-2 py-2 text-left">Tests attended</th>
              <th className="hidden px-2 py-2 text-left md:table-cell">Status</th>
            </tr>
          </thead>
          <tbody>
            {lb.rows.map((r) => {
              const mv = movementText(r.movement);
              const isOpen = open === r.group_id;
              return (
                <Fragment key={r.group_id}>
                  <tr className={`border-t ${r.rank === 1 ? "bg-[color-mix(in_oklch,var(--warning)_12%,white)]" : ""}`}>
                    <td className="px-2 py-1.5 tabular-nums">
                      {r.rank ?? "—"}
                      <span
                        className={`ml-1 text-xs ${r.movement && r.movement > 0 ? "text-[var(--success)]" : r.movement && r.movement < 0 ? "text-destructive" : "text-muted-foreground"}`}
                        title={mv.label}
                        aria-label={mv.label}
                      >
                        {mv.arrow}
                      </span>
                    </td>
                    <td className="px-2 py-1.5">
                      <button
                        type="button"
                        className="flex items-center gap-1.5 text-left font-medium hover:underline"
                        aria-expanded={isOpen}
                        onClick={() => setOpen(isOpen ? null : r.group_id)}
                      >
                        {isOpen ? <ChevronDown className="size-3.5" /> : <ChevronRight className="size-3.5" />}
                        <span aria-hidden>{r.emoji}</span>
                        {r.name}
                      </button>
                      <div className="text-xs text-muted-foreground">{r.members.map((m) => m.name).join(", ")}</div>
                    </td>
                    <td className="px-2 py-1.5 text-right font-semibold tabular-nums">{scoreText(lb, r)}</td>
                    <td className="hidden px-2 py-1.5 text-right tabular-nums text-muted-foreground sm:table-cell">
                      {lb.mode === "B"
                        ? `${marksText(r.total_marks)}`
                        : r.pct_of_max === null
                          ? "—"
                          : `${r.pct_of_max.toFixed(1)}%`}
                    </td>
                    <td className="px-2 py-1.5">
                      <Participation r={r} min={lb.participation_min} />
                    </td>
                    <td className="hidden px-2 py-1.5 md:table-cell">
                      {r.eligible ? (
                        <span className="text-xs text-muted-foreground">Eligible</span>
                      ) : (
                        <Badge variant="outline" className="text-destructive">
                          {r.reason}
                        </Badge>
                      )}
                    </td>
                  </tr>
                  {isOpen && (
                    <tr className="border-t bg-muted/30">
                      <td colSpan={6}>
                        <Detail lb={lb} r={r} />
                      </td>
                    </tr>
                  )}
                </Fragment>
              );
            })}
          </tbody>
        </table>
      </div>
      <p className="text-xs text-muted-foreground">
        <Badge variant="outline" className="mr-1">
          {lb.mode_label}
        </Badge>
        {lb.formula}
        {lb.participation_min !== null && ` A group can win only if its members attended at least ${lb.participation_min}% of member-test slots.`}
        {" "}Ties: higher % of max, then member attendance, then the latest test; still tied = joint winners.
      </p>
      {lb.tests.length >= 2 && lb.rows.some((r) => r.progress?.length) && (
        <section className="flex flex-col gap-1" aria-label="Group progress">
          <h3 className="text-sm font-medium">Group progress</h3>
          <p className="text-xs text-muted-foreground">
            {lb.mode === "B" ? "Pooled score % after each test." : "Running total of marks after each test."}
          </p>
          <LineChart
            ariaLabel="Cumulative group score after each test"
            labels={lb.tests.map((t) => shortDate(t.date) || t.name)}
            series={lb.rows.map((r) => ({ name: `${r.emoji ?? ""} ${r.name}`.trim(), values: r.progress ?? [], color: r.color ?? undefined }))}
            yMax={progressYMax(lb)}
            showAb={false}
          />
        </section>
      )}
      {lb.excluded_tests.length > 0 && (
        <p className="text-xs text-[oklch(0.5_0.13_75)]">
          Left out (results not uploaded): {lb.excluded_tests.map((t) => t.name).join(", ")}.
        </p>
      )}
    </div>
  );
}
