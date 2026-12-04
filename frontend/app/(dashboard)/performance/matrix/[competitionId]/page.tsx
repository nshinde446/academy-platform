"use client";

import { use, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowLeft, Award, Flag, RotateCcw, Trash2, Unlock } from "lucide-react";
import { useBranchId } from "@/store/user-store";
import { apiErrorMessage } from "@/lib/api-error";
import { PageHeader } from "@/components/layout/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { ErrorState } from "@/components/ui/error-state";
import { PromptDialog } from "@/components/ui/prompt-dialog";
import { TableSkeleton } from "@/components/ui/skeleton";
import { useToast } from "@/components/ui/toast";
import { MatrixGroupBuilder } from "../../_components/matrix-group-builder";
import { MatrixLeaderboardView } from "../../_components/matrix-leaderboard";
import { fmtDate, marksText } from "../../_components/shared";
import { downloadMatrixCertificate, useMatrix, useMatrixActions, useTestPicker } from "../../_hooks/use-performance";
import type { AbsentMode, MatrixDetail } from "../../_schemas/performance";

const CONFETTI = ["#ef4444", "#f59e0b", "#10b981", "#3b82f6", "#8b5cf6", "#ec4899"];

function Confetti() {
  return (
    <div className="pointer-events-none absolute inset-0 overflow-hidden motion-reduce:hidden" aria-hidden>
      <style>{`@keyframes mx-fall{0%{transform:translateY(-20px) rotate(0)}100%{transform:translateY(260px) rotate(540deg);opacity:0}}`}</style>
      {Array.from({ length: 36 }).map((_, i) => (
        <span
          key={i}
          className="absolute top-0 block h-2.5 w-1.5 rounded-sm"
          style={{
            left: `${(i * 37) % 100}%`,
            background: CONFETTI[i % CONFETTI.length],
            animation: `mx-fall ${2.2 + (i % 5) * 0.35}s ease-in ${(i % 9) * 0.25}s infinite`,
          }}
        />
      ))}
    </div>
  );
}

function WinnerBanner({ d, branchId }: { d: MatrixDetail; branchId: string | undefined }) {
  const toast = useToast();
  if (!d.winners.length) {
    return (
      <Card>
        <CardContent className="p-6 text-center text-sm text-muted-foreground">
          Closed without a winner — no group met the rules (for example the participation minimum).
        </CardContent>
      </Card>
    );
  }
  return (
    <Card className="relative overflow-hidden border-2 border-[oklch(0.8_0.14_85)]">
      <Confetti />
      <CardContent className="relative flex flex-col items-center gap-2 p-8 text-center">
        <Award className="size-10 text-[oklch(0.7_0.15_80)]" />
        <div className="text-sm uppercase tracking-wide text-muted-foreground">
          {d.winners.length > 1 ? "Joint winners" : "Winner"} · {d.batch_name}
        </div>
        {d.winners.map((w) => (
          <div key={w.group_id} className="flex flex-col items-center gap-1">
            <div className="text-4xl font-bold">
              {w.emoji} {w.name}
            </div>
            <div className="text-sm text-muted-foreground">{w.members.map((m) => m.name).join(", ")}</div>
            <div className="text-lg tabular-nums">{d.absent_mode === "B" ? `${w.score.toFixed(2)}%` : `${marksText(w.score)} marks`}</div>
            <Button
              size="sm"
              variant="secondary"
              onClick={async () => {
                if (!branchId) return;
                try {
                  await downloadMatrixCertificate(branchId, d.id, w.group_id, w.name);
                } catch (e) {
                  toast.error("Certificate failed", apiErrorMessage(e, "Try again."));
                }
              }}
            >
              Download certificate (PDF)
            </Button>
          </div>
        ))}
        <div className="text-xs text-muted-foreground">
          Declared {fmtDate(d.closed_at)}
          {d.closed_by_name ? ` by ${d.closed_by_name}` : ""} · {d.mode_label}
        </div>
      </CardContent>
    </Card>
  );
}

function AdminSettings({ d, branchId }: { d: MatrixDetail; branchId: string | undefined }) {
  const toast = useToast();
  const actions = useMatrixActions(branchId, d.id);
  const [manual, setManual] = useState(d.test_rule === "MANUAL");
  const [picked, setPicked] = useState<Set<string>>(new Set(d.test_ids));
  const end = new Date(`${d.end_date}T00:00:00`);
  end.setDate(end.getDate() + 31);
  const picker = useTestPicker(branchId, manual ? d.batch_id : "", d.start_date, end.toISOString().slice(0, 10));
  const draft = d.state === "DRAFT";

  async function patch(body: Record<string, unknown>, ok: string) {
    try {
      await actions.settings.mutateAsync(body);
      toast.success(ok);
    } catch (e) {
      toast.error("Could not update", apiErrorMessage(e, "Try again."));
    }
  }

  return (
    <Card>
      <CardContent className="flex flex-col gap-3 p-4 text-sm">
        <h3 className="font-medium">Admin settings</h3>
        <div className="flex flex-wrap items-center gap-3">
          <label className="flex items-center gap-1.5">
            Mode
            <select
              value={d.absent_mode}
              disabled={!draft}
              onChange={(e) => patch({ absent_mode: e.target.value as AbsentMode }, "Mode updated")}
              className="h-8 rounded-md border bg-background px-2"
              aria-label="Competition absent mode"
            >
              <option value="A">A — Count as 0</option>
              <option value="B">B — Exclude</option>
            </select>
          </label>
          <label className="flex items-center gap-1.5">
            Group size
            <select
              value={d.group_size}
              disabled={!draft}
              onChange={(e) => patch({ group_size: Number(e.target.value) }, "Group size updated")}
              className="h-8 rounded-md border bg-background px-2"
              aria-label="Competition group size"
            >
              <option value={5}>5</option>
              <option value={10}>10</option>
            </select>
          </label>
          <label className="flex items-center gap-1.5">
            <input type="checkbox" checked={d.allow_plus_one} disabled={!draft} onChange={(e) => patch({ allow_plus_one: e.target.checked }, "Updated")} />
            Allow one group of {d.group_size + 1}
          </label>
          {!draft && <span className="text-xs text-muted-foreground">Mode and groups are locked after the start.</span>}
        </div>
        <div className="flex flex-col gap-2">
          <label className="flex items-center gap-1.5">
            <input type="checkbox" checked={manual} onChange={(e) => setManual(e.target.checked)} />
            Pick the tests manually (for example include a test uploaded after the month)
          </label>
          {manual && (
            <>
              <ul className="max-h-48 divide-y overflow-auto rounded-md border">
                {(picker.data ?? []).map((t) => (
                  <li key={t.test_id}>
                    <label className={`flex items-center gap-2 px-2 py-1 ${t.void_reason ? "opacity-60" : ""}`}>
                      <input
                        type="checkbox"
                        aria-label={t.name}
                        checked={picked.has(t.test_id)}
                        onChange={() =>
                          setPicked((s) => {
                            const n = new Set(s);
                            if (n.has(t.test_id)) n.delete(t.test_id);
                            else n.add(t.test_id);
                            return n;
                          })
                        }
                      />
                      {t.name} <span className="text-xs text-muted-foreground">{fmtDate(t.date)}</span>
                      {t.void_reason && <span className="text-xs text-[oklch(0.5_0.13_75)]">no results</span>}
                    </label>
                  </li>
                ))}
                {picker.data?.length === 0 && <li className="p-2 text-xs text-muted-foreground">No tests found.</li>}
              </ul>
              <div className="flex gap-2">
                <Button size="sm" disabled={!picked.size} onClick={() => patch({ test_rule: "MANUAL", test_ids: [...picked] }, "Test selection saved")}>
                  Use these {picked.size} tests
                </Button>
              </div>
            </>
          )}
          {!manual && d.test_rule === "MANUAL" && (
            <Button size="sm" variant="secondary" className="self-start" onClick={() => patch({ test_rule: "MONTH" }, "Back to all tests of the month")}>
              Use all tests of the month again
            </Button>
          )}
        </div>
      </CardContent>
    </Card>
  );
}

function LateJoiners({ d, branchId }: { d: MatrixDetail; branchId: string | undefined }) {
  const toast = useToast();
  const actions = useMatrixActions(branchId, d.id);
  if (!d.unassigned.length) return null;
  const withRoom = d.groups.filter((g) => g.members.length < d.group_size);
  return (
    <Card>
      <CardContent className="flex flex-col gap-2 p-4 text-sm">
        <h3 className="font-medium">Joined after the start ({d.unassigned.length})</h3>
        <p className="text-xs text-muted-foreground">They can join a group that has room; tests before today won&apos;t count for them.</p>
        <ul className="flex flex-col gap-1">
          {d.unassigned.map((p) => (
            <li key={p.student_id} className="flex flex-wrap items-center justify-between gap-2">
              <span>
                {p.name} {p.roll && <span className="text-xs text-muted-foreground">{p.roll}</span>}
              </span>
              <select
                aria-label={`Add ${p.name} to a group`}
                defaultValue=""
                disabled={!withRoom.length || actions.lateJoiner.isPending}
                onChange={async (e) => {
                  if (!e.target.value) return;
                  try {
                    await actions.lateJoiner.mutateAsync({ group_id: e.target.value, student_id: p.student_id });
                    toast.success(`${p.name} added`);
                  } catch (err) {
                    toast.error("Could not add", apiErrorMessage(err, "Try again."));
                  }
                }}
                className="h-8 rounded-md border bg-background px-2"
              >
                <option value="">{withRoom.length ? "Add to group…" : "Every group is full"}</option>
                {withRoom.map((g) => (
                  <option key={g.id} value={g.id}>
                    {g.emoji} {g.name} ({g.members.length}/{d.group_size})
                  </option>
                ))}
              </select>
            </li>
          ))}
        </ul>
      </CardContent>
    </Card>
  );
}

export default function MatrixCompetitionPage({ params }: { params: Promise<{ competitionId: string }> }) {
  const { competitionId } = use(params);
  const { branchId } = useBranchId();
  const router = useRouter();
  const toast = useToast();
  const q = useMatrix(branchId, competitionId);
  const actions = useMatrixActions(branchId, competitionId);
  const [tab, setTab] = useState<"groups" | "leaderboard" | null>(null);
  const [confirm, setConfirm] = useState<"" | "close" | "unlock" | "delete">("");
  const [reopening, setReopening] = useState(false);

  if (q.isError) {
    const st = (q.error as { response?: { status?: number } })?.response?.status;
    return (
      <ErrorState
        title={st === 403 ? "This competition belongs to a batch not assigned to you" : st === 404 ? "Competition not found" : "Could not load the competition"}
        onRetry={st === 403 || st === 404 ? undefined : () => q.refetch()}
      />
    );
  }
  const d = q.data;
  if (!d) return <TableSkeleton rows={10} />;
  const view = tab ?? (d.state === "DRAFT" ? "groups" : "leaderboard");
  const month = new Date(`${d.month.slice(0, 7)}-01T00:00:00`).toLocaleDateString("en-IN", { month: "long", year: "numeric" });

  async function run(kind: "close" | "unlock" | "delete") {
    try {
      if (kind === "close") {
        await actions.close.mutateAsync();
        toast.success("Competition closed — winner declared");
      } else if (kind === "unlock") {
        await actions.unlock.mutateAsync();
        toast.success("Unlocked — groups can be edited again");
        setTab("groups");
      } else {
        await actions.remove.mutateAsync();
        toast.success("Competition deleted");
        router.push("/performance/matrix");
      }
    } catch (e) {
      toast.error("Not done", apiErrorMessage(e, "Try again."));
    }
  }

  return (
    <div className="flex flex-col gap-5">
      <PageHeader
        title={`${d.batch_name} · ${month}`}
        description="Build groups, lock and start; the leaderboard then follows every uploaded test. Close at month end to declare the winner."
        actions={
          <Button variant="ghost" size="sm" render={<Link href="/performance/matrix" />}>
            <ArrowLeft /> Competitions
          </Button>
        }
      >
        <div className="flex flex-wrap items-center justify-between gap-2 text-sm text-muted-foreground">
          <span className="flex flex-wrap items-center gap-2">
            <Badge variant={d.state === "ACTIVE" ? "default" : "outline"}>{d.state === "DRAFT" ? "Draft" : d.state === "ACTIVE" ? "Active" : "Closed"}</Badge>
            <span>
              {fmtDate(d.start_date)} – {fmtDate(d.end_date)} · groups of {d.group_size} · {d.mode_label}
              {d.absent_mode === "B" ? ` · participation ≥ ${d.min_participation_pct}%` : ""}
              {d.test_rule === "MANUAL" ? ` · ${d.test_ids.length} selected tests` : " · all tests of the month"}
              {d.teacher_name ? ` · ${d.teacher_name}` : ""}
            </span>
          </span>
          <div className="flex flex-wrap gap-1">
            {d.state === "ACTIVE" && (
              <Button size="sm" onClick={() => setConfirm("close")}>
                <Flag /> Close &amp; declare winner
              </Button>
            )}
            {d.state === "ACTIVE" && d.can_admin && (
              <Button size="sm" variant="ghost" onClick={() => setConfirm("unlock")}>
                <Unlock /> Unlock
              </Button>
            )}
            {d.state === "CLOSED" && d.can_admin && (
              <Button size="sm" variant="ghost" onClick={() => setReopening(true)}>
                <RotateCcw /> Reopen
              </Button>
            )}
            {d.state === "DRAFT" && d.can_admin && (
              <Button size="sm" variant="ghost" className="text-destructive" onClick={() => setConfirm("delete")}>
                <Trash2 /> Delete
              </Button>
            )}
          </div>
        </div>
      </PageHeader>

      {d.state === "CLOSED" && <WinnerBanner d={d} branchId={branchId} />}
      {d.can_admin && d.state !== "CLOSED" && <AdminSettings key={`${d.state}-${d.test_rule}-${d.test_ids.join()}`} d={d} branchId={branchId} />}
      {d.state === "ACTIVE" && <LateJoiners d={d} branchId={branchId} />}

      <div className="flex gap-1" role="tablist" aria-label="Competition view">
        {(["groups", "leaderboard"] as const).map((t) => (
          <Button key={t} size="sm" role="tab" aria-selected={view === t} variant={view === t ? "default" : "secondary"} onClick={() => setTab(t)}>
            {t === "groups" ? "Groups" : d.state === "CLOSED" ? "Final leaderboard" : "Leaderboard"}
          </Button>
        ))}
      </div>

      {view === "groups" ? (
        d.can_edit_groups ? (
          <MatrixGroupBuilder key={d.groups.map((g) => `${g.id}:${g.name}:${g.members.length}`).join("|")} d={d} branchId={branchId} />
        ) : (
          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
            {d.groups.map((g) => (
              <Card key={g.id} className="overflow-hidden">
                <div className="h-2" style={{ background: g.color ?? "#64748b" }} />
                <CardContent className="p-3">
                  <div className="font-medium">
                    {g.emoji} {g.name}
                  </div>
                  <ul className="mt-1 text-sm">
                    {g.members.map((m) => (
                      <li key={m.student_id}>
                        {m.name}
                        {m.roll && <span className="ml-1 text-xs text-muted-foreground">{m.roll}</span>}
                        {m.counts_from && <span className="ml-1 text-xs text-muted-foreground">(from {fmtDate(m.counts_from)})</span>}
                        {m.left_on && <span className="ml-1 text-xs text-muted-foreground">(left {fmtDate(m.left_on)})</span>}
                      </li>
                    ))}
                  </ul>
                </CardContent>
              </Card>
            ))}
          </div>
        )
      ) : (
        <MatrixLeaderboardView lb={d.leaderboard} />
      )}

      <ConfirmDialog
        open={confirm !== ""}
        onOpenChange={(o) => !o && setConfirm("")}
        title={confirm === "close" ? "Close and declare the winner?" : confirm === "unlock" ? "Unlock the competition?" : "Delete this competition?"}
        description={
          confirm === "close"
            ? "The current leaderboard is frozen and the top group is declared the winner. An admin can reopen it later (recorded in the audit log)."
            : confirm === "unlock"
              ? "Allowed only before any test counts. Groups and the mode become editable again."
              : "The draft competition and its groups will be removed."
        }
        confirmLabel={confirm === "close" ? "Close & declare" : confirm === "unlock" ? "Unlock" : "Delete"}
        destructive={confirm === "delete"}
        onConfirm={() => (confirm ? run(confirm) : undefined)}
      />
      <PromptDialog
        open={reopening}
        onOpenChange={setReopening}
        title="Reopen the competition?"
        description="The declared winner is withdrawn and the leaderboard goes live again. The reason is kept in the audit log."
        label="Reason"
        placeholder="e.g. Test 4 marks were corrected"
        required
        confirmLabel="Reopen"
        onConfirm={async (reason) => {
          try {
            await actions.reopen.mutateAsync(reason);
            toast.success("Reopened");
          } catch (e) {
            toast.error("Could not reopen", apiErrorMessage(e, "Give a reason of 5+ characters."));
          }
        }}
      />
    </div>
  );
}
