"use client";

import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Dialog,
  DialogClose,
  DialogDescription,
  DialogPopup,
  DialogTitle,
} from "@/components/ui/dialog";
import { apiErrorMessage } from "@/lib/api-error";
import {
  OMR_TYPES,
  type SubjectColumn,
  type TestSummary,
  type TestUpdateInput,
} from "../_schemas/test-portal";

const SELECT_CLASS =
  "flex h-9 w-full rounded-lg border border-input bg-background px-3 text-sm";

function toDateInput(iso: string | null): string {
  return iso ? iso.slice(0, 10) : "";
}

interface Props {
  test: TestSummary;
  // Per-subject columns (from the rank list) — empty for an OMR test.
  subjects: SubjectColumn[];
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onSubmit: (data: TestUpdateInput) => Promise<void>;
}

/**
 * Edit a test's header fields. Batches and subjects are fixed once created
 * (changing them would orphan uploaded marks), so only name, date, OMR type and
 * marks are editable here. Mount with a `key` per test so state resets.
 */
export function EditTestDialog({ test, subjects, open, onOpenChange, onSubmit }: Props) {
  const perSubject = subjects.length > 0;
  const [name, setName] = useState(test.name);
  const [date, setDate] = useState(toDateInput(test.scheduled_at));
  const [omrType, setOmrType] = useState(test.omr_type ?? "");
  const [total, setTotal] = useState(String(test.total_marks));
  const [subjectTotals, setSubjectTotals] = useState<Record<string, string>>(() =>
    Object.fromEntries(subjects.map((s) => [s.subject_id, String(s.total_marks ?? "")])),
  );
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    if (!name.trim()) return setError("Test name is required");

    const data: TestUpdateInput = {
      name: name.trim(),
      scheduled_at: date ? new Date(date).toISOString() : null,
    };
    if (perSubject) {
      const totals: Record<string, number> = {};
      for (const s of subjects) {
        const m = Number(subjectTotals[s.subject_id]);
        if (!Number.isFinite(m) || m <= 0)
          return setError(`${s.subject_name} needs total marks > 0`);
        totals[s.subject_id] = m;
      }
      data.subject_totals = totals;
    } else {
      const m = Number(total);
      if (!Number.isFinite(m) || m <= 0) return setError("Total marks must be > 0");
      data.total_marks = m;
      data.omr_type = omrType || null;
    }

    setBusy(true);
    try {
      await onSubmit(data);
      onOpenChange(false);
    } catch (err) {
      setError(apiErrorMessage(err, "Could not save the test"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog open={open} onOpenChange={(o) => !busy && onOpenChange(o)}>
      <DialogPopup className="max-w-md">
        <DialogTitle>Edit test</DialogTitle>
        <DialogDescription>
          Batches and subjects can&apos;t change once a test exists — delete and
          re-create it for that. Changing total marks re-computes percentages.
        </DialogDescription>
        <form onSubmit={handleSubmit} className="mt-4 flex flex-col gap-3">
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="edit-test-name">Test name</Label>
            <Input
              id="edit-test-name"
              value={name}
              onChange={(e) => setName(e.target.value)}
              autoFocus
            />
          </div>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="edit-test-date">Test date</Label>
              <Input
                id="edit-test-date"
                type="date"
                value={date}
                onChange={(e) => setDate(e.target.value)}
              />
            </div>
            {!perSubject && (
              <div className="flex flex-col gap-1.5">
                <Label htmlFor="edit-test-omr">OMR sheet</Label>
                <select
                  id="edit-test-omr"
                  className={SELECT_CLASS}
                  value={omrType}
                  onChange={(e) => setOmrType(e.target.value)}
                >
                  <option value="">—</option>
                  {OMR_TYPES.map((t) => (
                    <option key={t} value={t}>
                      {t}
                    </option>
                  ))}
                </select>
              </div>
            )}
          </div>

          {perSubject ? (
            <fieldset className="flex flex-col gap-2">
              <legend className="mb-1 text-sm font-medium">Marks per subject</legend>
              {subjects.map((s) => (
                <div key={s.subject_id} className="flex items-center gap-2">
                  <Label htmlFor={`edit-sub-${s.subject_id}`} className="flex-1">
                    {s.subject_name}
                  </Label>
                  <Input
                    id={`edit-sub-${s.subject_id}`}
                    type="number"
                    min={1}
                    step="any"
                    className="w-28"
                    value={subjectTotals[s.subject_id] ?? ""}
                    onChange={(e) =>
                      setSubjectTotals((p) => ({ ...p, [s.subject_id]: e.target.value }))
                    }
                  />
                </div>
              ))}
            </fieldset>
          ) : (
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="edit-test-total">Total marks</Label>
              <Input
                id="edit-test-total"
                type="number"
                min={1}
                step="any"
                value={total}
                onChange={(e) => setTotal(e.target.value)}
              />
            </div>
          )}

          {error && (
            <p className="text-sm text-destructive" role="alert">
              {error}
            </p>
          )}
          <div className="mt-2 flex justify-end gap-2">
            <DialogClose
              render={
                <Button type="button" variant="outline" disabled={busy}>
                  Cancel
                </Button>
              }
            />
            <Button type="submit" disabled={busy}>
              {busy ? "Saving…" : "Save changes"}
            </Button>
          </div>
        </form>
      </DialogPopup>
    </Dialog>
  );
}
