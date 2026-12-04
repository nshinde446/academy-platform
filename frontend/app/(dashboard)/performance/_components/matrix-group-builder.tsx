"use client";

import { useMemo, useState } from "react";
import { Dices, Lock, Plus, Save, Sparkles, Trash2 } from "lucide-react";
import { apiErrorMessage } from "@/lib/api-error";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { Input } from "@/components/ui/input";
import { useToast } from "@/components/ui/toast";
import { fetchMatrixSuggestion, useMatrixActions } from "../_hooks/use-performance";
import { COLORS, EMOJIS, draftFrom, layoutIssues, moveStudent, nameError, newKey, pickName } from "../_lib/matrix";
import type { MatrixDetail, MatrixGroupDraft, MatrixPerson } from "../_schemas/performance";

const POOL = "__pool__";

function Chip({
  p,
  groups,
  current,
  onMove,
}: {
  p: MatrixPerson;
  groups: MatrixGroupDraft[];
  current: string | null;
  onMove: (key: string | null) => void;
}) {
  return (
    <li
      draggable
      onDragStart={(e) => e.dataTransfer.setData("text/plain", p.student_id)}
      className="flex cursor-grab items-center justify-between gap-2 rounded-md border bg-background px-2 py-1 text-sm active:cursor-grabbing"
    >
      <span className="truncate">
        {p.name}
        {p.roll && <span className="ml-1 text-xs text-muted-foreground">{p.roll}</span>}
      </span>
      <select
        aria-label={`Move ${p.name}`}
        value={current ?? POOL}
        onChange={(e) => onMove(e.target.value === POOL ? null : e.target.value)}
        className="h-6 max-w-[110px] rounded border bg-background px-1 text-xs"
      >
        <option value={POOL}>Unassigned</option>
        {groups.map((g) => (
          <option key={g.key} value={g.key}>
            {g.name}
          </option>
        ))}
      </select>
    </li>
  );
}

/** Teacher's group builder (PRD §6.4.3). Keyed by the server layout so it
 *  re-initialises after every save rather than syncing state in an effect. */
export function MatrixGroupBuilder({ d, branchId }: { d: MatrixDetail; branchId: string | undefined }) {
  const toast = useToast();
  const actions = useMatrixActions(branchId, d.id);
  const [groups, setGroups] = useState<MatrixGroupDraft[]>(() => draftFrom(d));
  const [dirty, setDirty] = useState(false);
  const [confirmLock, setConfirmLock] = useState(false);
  const [suggesting, setSuggesting] = useState(false);

  const people = useMemo(() => {
    const m = new Map<string, MatrixPerson>();
    d.unassigned.forEach((p) => m.set(p.student_id, p));
    d.groups.forEach((g) => g.members.forEach((p) => m.set(p.student_id, p)));
    return m;
  }, [d]);
  const placed = new Set(groups.flatMap((g) => g.student_ids));
  const pool = [...people.values()].filter((p) => !placed.has(p.student_id)).sort((a, b) => a.name.localeCompare(b.name));
  const issues = layoutIssues(groups.map((g) => g.student_ids.length), pool.length, d.group_size, d.allow_plus_one);
  const nameErrs = groups.map((g, i) => nameError(g.name, groups.filter((_, j) => j !== i).map((o) => o.name)));
  const allPoolNames = [...d.name_pool, ...d.groups.map((g) => g.name)];

  function update(next: MatrixGroupDraft[]) {
    setGroups(next);
    setDirty(true);
  }
  const move = (sid: string, key: string | null) => update(moveStudent(groups, sid, key));

  function addGroup() {
    const name = pickName(allPoolNames, groups.map((g) => g.name)) ?? `Group ${groups.length + 1}`;
    const i = groups.length;
    update([...groups, { key: newKey(), name, emoji: EMOJIS[i % EMOJIS.length], color: COLORS[i % COLORS.length], student_ids: [] }]);
  }

  async function suggest() {
    if (!branchId) return;
    setSuggesting(true);
    try {
      const s = await fetchMatrixSuggestion(branchId, d.id);
      if (!s.groups.length) {
        toast.error("Can't propose groups", s.issues.join(" "));
        return;
      }
      update(s.groups.map((g) => ({ key: newKey(), name: g.name, emoji: g.emoji, color: g.color, student_ids: g.student_ids })));
      toast.success(
        "Balanced groups proposed",
        s.based_on_tests ? `Based on ${s.based_on_tests} earlier tests — adjust as you like, then save.` : "No earlier tests to balance on — review and save.",
      );
    } catch (e) {
      toast.error("Could not suggest groups", apiErrorMessage(e, "Try again."));
    } finally {
      setSuggesting(false);
    }
  }

  async function save(): Promise<boolean> {
    try {
      await actions.saveGroups.mutateAsync(groups);
      setDirty(false);
      return true;
    } catch (e) {
      toast.error("Could not save groups", apiErrorMessage(e, "Check the group names."));
      return false;
    }
  }

  async function lockStart() {
    if (dirty && !(await save())) return;
    try {
      await actions.lock.mutateAsync();
      toast.success("Competition started — groups and mode are locked");
    } catch (e) {
      toast.error("Can't start yet", apiErrorMessage(e, "Fix the group issues first."));
    }
  }

  const drop = (key: string | null) => (e: React.DragEvent) => {
    e.preventDefault();
    const sid = e.dataTransfer.getData("text/plain");
    if (sid) move(sid, key);
  };

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm text-muted-foreground">
          Groups of {d.group_size}
          {d.allow_plus_one ? ` (one group may have ${d.group_size + 1})` : ""}
          {d.plan ? ` · suggested split: ${d.plan.join(" + ")}` : ""}. Drag students into groups or use the picker on each name.
        </p>
        <div className="flex flex-wrap gap-2">
          <Button size="sm" variant="secondary" onClick={suggest} disabled={suggesting}>
            <Sparkles /> {suggesting ? "Balancing…" : "Suggest balanced groups"}
          </Button>
          <Button size="sm" variant="secondary" onClick={addGroup}>
            <Plus /> Add group
          </Button>
          <Button size="sm" variant="secondary" onClick={save} disabled={!dirty || actions.saveGroups.isPending || nameErrs.some(Boolean)}>
            <Save /> {actions.saveGroups.isPending ? "Saving…" : dirty ? "Save" : "Saved"}
          </Button>
          <Button size="sm" onClick={() => setConfirmLock(true)} disabled={issues.length > 0 || nameErrs.some(Boolean)}>
            <Lock /> Lock &amp; Start
          </Button>
        </div>
      </div>

      {issues.length > 0 && (
        <ul className="rounded-md border border-[color-mix(in_oklch,var(--warning)_40%,white)] bg-[color-mix(in_oklch,var(--warning)_8%,white)] p-3 text-sm" aria-live="polite">
          {issues.map((i) => (
            <li key={i}>• {i}</li>
          ))}
        </ul>
      )}

      <div className="grid gap-4 lg:grid-cols-[280px_1fr]">
        <Card onDragOver={(e) => e.preventDefault()} onDrop={drop(null)}>
          <CardContent className="flex flex-col gap-2 p-3">
            <h3 className="text-sm font-medium">Unassigned ({pool.length})</h3>
            <ul className="flex max-h-[60vh] flex-col gap-1 overflow-auto">
              {pool.map((p) => (
                <Chip key={p.student_id} p={p} groups={groups} current={null} onMove={(k) => move(p.student_id, k)} />
              ))}
              {pool.length === 0 && <li className="text-xs text-muted-foreground">Everyone is in a group.</li>}
            </ul>
          </CardContent>
        </Card>
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {groups.map((g, i) => (
            <Card key={g.key} className="overflow-hidden" onDragOver={(e) => e.preventDefault()} onDrop={drop(g.key)}>
              <div className="h-2" style={{ background: g.color ?? "#64748b" }} />
              <CardContent className="flex flex-col gap-2 p-3">
                <div className="flex items-center gap-1">
                  <select
                    aria-label={`Emoji for ${g.name}`}
                    value={g.emoji ?? ""}
                    onChange={(e) => update(groups.map((x) => (x.key === g.key ? { ...x, emoji: e.target.value } : x)))}
                    className="h-8 rounded border bg-background px-1"
                  >
                    {EMOJIS.map((em) => (
                      <option key={em} value={em}>
                        {em}
                      </option>
                    ))}
                  </select>
                  <Input
                    aria-label={`Name of group ${i + 1}`}
                    value={g.name}
                    maxLength={30}
                    onChange={(e) => update(groups.map((x) => (x.key === g.key ? { ...x, name: e.target.value } : x)))}
                    className="h-8"
                  />
                  <Button
                    size="icon-sm"
                    variant="ghost"
                    aria-label={`Random name for ${g.name}`}
                    onClick={() => {
                      const n = pickName(allPoolNames, groups.map((x) => x.name));
                      if (n) update(groups.map((x) => (x.key === g.key ? { ...x, name: n } : x)));
                    }}
                  >
                    <Dices />
                  </Button>
                  <Button size="icon-sm" variant="ghost" aria-label={`Remove ${g.name}`} onClick={() => update(groups.filter((x) => x.key !== g.key))}>
                    <Trash2 />
                  </Button>
                </div>
                {nameErrs[i] && <p className="text-xs text-destructive">{nameErrs[i]}</p>}
                <p className="text-xs text-muted-foreground">
                  {g.student_ids.length}/{d.group_size} members
                </p>
                <ul className="flex min-h-[48px] flex-col gap-1">
                  {g.student_ids.map((sid) => {
                    const p = people.get(sid);
                    return p ? <Chip key={sid} p={p} groups={groups} current={g.key} onMove={(k) => move(sid, k)} /> : null;
                  })}
                  {g.student_ids.length === 0 && <li className="rounded border border-dashed p-2 text-center text-xs text-muted-foreground">Drop students here</li>}
                </ul>
              </CardContent>
            </Card>
          ))}
          {groups.length === 0 && (
            <div className="rounded-md border border-dashed p-6 text-center text-sm text-muted-foreground sm:col-span-2 xl:col-span-3">
              No groups yet — add one, or let the system suggest balanced groups.
            </div>
          )}
        </div>
      </div>

      <ConfirmDialog
        open={confirmLock}
        onOpenChange={setConfirmLock}
        title="Lock groups and start?"
        description={`Groups and the absent mode (${d.mode_label}) are locked once the competition starts. The leaderboard then updates as tests are uploaded.`}
        confirmLabel="Lock & Start"
        onConfirm={lockStart}
      />
    </div>
  );
}
