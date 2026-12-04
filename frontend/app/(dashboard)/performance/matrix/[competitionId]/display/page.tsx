"use client";

import { use } from "react";
import Link from "next/link";
import { X } from "lucide-react";
import { useBranchId } from "@/store/user-store";
import { Button } from "@/components/ui/button";
import { ErrorState } from "@/components/ui/error-state";
import { Confetti } from "../../../_components/matrix-confetti";
import { marksText } from "../../../_components/shared";
import { useMatrix } from "../../../_hooks/use-performance";
import { movementText } from "../../../_lib/matrix";
import type { MatrixDetail, MatrixRow } from "../../../_schemas/performance";

function score(d: MatrixDetail, v: number) {
  return d.absent_mode === "B" ? `${v.toFixed(1)}%` : marksText(v);
}

function Podium({ d, rows }: { d: MatrixDetail; rows: MatrixRow[] }) {
  const top = rows.filter((r) => r.rank !== null && r.rank <= 3).slice(0, 3);
  const order = [top[1], top[0], top[2]].filter(Boolean) as MatrixRow[];
  const h: Record<number, string> = { 1: "h-48", 2: "h-36", 3: "h-28" };
  return (
    <div className="flex items-end justify-center gap-6" aria-label="Top three groups">
      {order.map((r) => (
        <div key={r.group_id} className="flex w-56 flex-col items-center gap-2 text-center">
          <span className="text-6xl" aria-hidden>
            {r.emoji ?? "🏅"}
          </span>
          <span className="text-2xl font-bold">{r.name}</span>
          <span className="text-xl tabular-nums text-muted-foreground">{score(d, r.score)}</span>
          <div
            className={`flex w-full items-start justify-center rounded-t-xl pt-2 text-4xl font-black text-white ${h[r.rank ?? 3] ?? "h-28"}`}
            style={{ background: r.color ?? "#64748b" }}
          >
            {r.rank}
          </div>
        </div>
      ))}
    </div>
  );
}

/** Full-screen, read-only leaderboard for the classroom projector: big type,
 *  names and scores only (no notes, no admin controls). Refreshes every
 *  minute while the competition is active. */
export default function MatrixDisplayPage({ params }: { params: Promise<{ competitionId: string }> }) {
  const { competitionId } = use(params);
  const { branchId } = useBranchId();
  const q = useMatrix(branchId, competitionId);
  const d = q.data;

  return (
    <div className="fixed inset-0 z-50 flex flex-col overflow-auto bg-background p-8">
      <div className="flex items-start justify-between gap-4">
        <div>
          <div className="text-sm uppercase tracking-widest text-muted-foreground">MATRIX competition</div>
          <h1 className="text-4xl font-black">
            {d ? `${d.batch_name} · ${new Date(`${d.month.slice(0, 7)}-01T00:00:00`).toLocaleDateString("en-IN", { month: "long", year: "numeric" })}` : "Loading…"}
          </h1>
        </div>
        <Button variant="secondary" render={<Link href={`/performance/matrix/${competitionId}`} />}>
          <X /> Exit display
        </Button>
      </div>

      {q.isError ? (
        <div className="mt-10">
          <ErrorState title="Could not load the competition" onRetry={() => q.refetch()} />
        </div>
      ) : !d ? (
        <div className="mt-10 h-64 animate-pulse rounded-xl bg-muted" aria-busy="true" />
      ) : d.state === "CLOSED" && d.winners.length ? (
        <div className="relative mt-10 flex flex-1 flex-col items-center justify-center gap-4 overflow-hidden rounded-2xl border-4 border-[oklch(0.8_0.14_85)] p-10 text-center">
          <Confetti />
          <div className="text-2xl uppercase tracking-widest text-muted-foreground">{d.winners.length > 1 ? "Joint winners" : "Winner"}</div>
          {d.winners.map((w) => (
            <div key={w.group_id} className="relative flex flex-col items-center gap-2">
              <div className="text-7xl font-black">
                {w.emoji} {w.name}
              </div>
              <div className="text-2xl">{w.members.map((m) => m.name).join(" · ")}</div>
              <div className="text-3xl tabular-nums">{score(d, w.score)}</div>
            </div>
          ))}
        </div>
      ) : (
        <div className="mt-8 flex flex-col gap-10">
          {d.leaderboard.tests.length === 0 ? (
            <p className="text-center text-2xl text-muted-foreground">The leaderboard starts with the first test of the month.</p>
          ) : (
            <Podium d={d} rows={d.leaderboard.rows} />
          )}
          <ol className="mx-auto flex w-full max-w-4xl flex-col gap-2">
            {d.leaderboard.rows.map((r) => {
              const mv = movementText(r.movement);
              return (
                <li key={r.group_id} className="flex items-center gap-4 rounded-xl border-l-8 bg-muted/40 px-5 py-3 text-2xl" style={{ borderColor: r.color ?? "#64748b" }}>
                  <span className="w-10 text-right font-black tabular-nums">{r.rank ?? "—"}</span>
                  <span aria-label={mv.label} className={`w-12 text-base ${r.movement && r.movement > 0 ? "text-[var(--success)]" : r.movement && r.movement < 0 ? "text-destructive" : "text-muted-foreground"}`}>
                    {mv.arrow}
                  </span>
                  <span className="flex-1">
                    <span aria-hidden>{r.emoji}</span> <span className="font-bold">{r.name}</span>
                    <span className="block text-sm text-muted-foreground">{r.members.map((m) => m.name).join(", ")}</span>
                  </span>
                  <span className="font-bold tabular-nums">{score(d, r.score)}</span>
                </li>
              );
            })}
          </ol>
          <p className="text-center text-sm text-muted-foreground">{d.leaderboard.formula}</p>
        </div>
      )}
    </div>
  );
}
