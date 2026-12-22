"use client";

import { type CSSProperties, useRef, useState } from "react";
import {
  Table,
  TableHeader,
  TableBody,
  TableRow,
  TableHead,
  TableCell,
} from "@/components/ui/table";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { TableSkeleton } from "@/components/ui/skeleton";
import { useToast } from "@/components/ui/toast";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { apiErrorMessage } from "@/lib/api-error";
import {
  useClearResults,
  useDismissReview,
  useDownloadAnswerKey,
  useDownloadRankList,
  useRankList,
  useUploadAnswerKey,
  useUploadResult,
  useUploadSubjectCsv,
} from "../_hooks/use-test-portal";
import type { RankRow, ReviewRow, TestSummary } from "../_schemas/test-portal";
import { cellColor, columnBounds } from "../_lib/color-scale";
import { ResolveReviewDialog } from "./resolve-review-dialog";
import { ResultStats } from "./result-stats";

// What the last upload did, shown as a banner until dismissed — a toast
// disappears before anyone reads "0 matched · 105 to review".
interface UploadOutcome {
  title: string;
  matched: number;
  absent: number;
  review: number;
  notes: string[];
}

// "Physics (50)" — the max marks come straight from the test setup, so a test
// with Physics 25 or Maths 120 shows correctly. Bare label when unknown.
function withMax(label: string, total: number | null | undefined): string {
  return total == null ? label : `${label} (${total})`;
}

/** The student's batch as a coloured pill (one colour per batch, §7.3). */
export function BatchPill({ row }: { row: Pick<RankRow, "batch_name" | "batch_color"> }) {
  if (!row.batch_name) return null;
  return (
    <span
      className="ml-2 inline-block rounded-full px-2 py-0.5 text-[11px] font-medium"
      style={{ backgroundColor: row.batch_color ?? undefined, color: "#111827" }}
    >
      {row.batch_name}
    </span>
  );
}

/** "Maths, then Physics, then Chemistry (PCM)". */
export function tieBreakText(tb: { stream: string; order: string[] } | null | undefined): string | null {
  if (!tb || tb.order.length === 0) return null;
  return `${tb.order.join(", then ")} (${tb.stream})`;
}

export function RankList({
  branchId,
  test,
}: {
  branchId: string | undefined;
  test: TestSummary;
}) {
  const toast = useToast();
  const fileRef = useRef<HTMLInputElement>(null);
  const keyRef = useRef<HTMLInputElement>(null);
  const subjectFileRef = useRef<HTMLInputElement>(null);
  const query = useRankList(branchId, test.id);
  const upload = useUploadResult(branchId);
  const uploadSubject = useUploadSubjectCsv(branchId);
  const download = useDownloadRankList(branchId);
  const uploadKey = useUploadAnswerKey(branchId);
  const downloadKey = useDownloadAnswerKey(branchId);
  const clearResults = useClearResults(branchId);
  const dismissReview = useDismissReview(branchId);
  const [resolving, setResolving] = useState<ReviewRow | null>(null);
  const [outcome, setOutcome] = useState<UploadOutcome | null>(null);
  const [confirmClear, setConfirmClear] = useState(false);
  // Which subject's per-subject CSV is being picked (per-subject flow).
  const [pendingSubject, setPendingSubject] = useState<{ id: string; name: string } | null>(null);
  const rl = query.data;
  // A per-subject test exposes its subjects (set at create time); an OMR test
  // has none, so it keeps the single ZipGrade upload + single Marks column.
  const subjects = rl?.subjects ?? [];
  const perSubject = subjects.length > 0;
  const multiBatch = !!rl?.multi_batch;
  const tieText = tieBreakText(rl?.tie_break);

  // Per-column colour-scale bounds, computed over appeared students only (the
  // absentees are grouped separately, so they never drag the scale). One for the
  // Total column, one per subject column.
  const ranked = rl?.ranked ?? [];
  const totalBounds = columnBounds(ranked.map((r) => r.marks_obtained));
  const subjectBounds = new Map(
    subjects.map((s) => [
      s.subject_name,
      columnBounds(ranked.map((r) => r.subject_marks?.[s.subject_name])),
    ]),
  );
  // Cell background for a marks column, with readable dark text on the tint.
  function scaleStyle(
    value: number | null | undefined,
    bounds: { min: number; max: number } | undefined,
  ): CSSProperties | undefined {
    const bg = bounds ? cellColor(value, bounds.min, bounds.max) : undefined;
    return bg ? { backgroundColor: bg, color: "#111827" } : undefined;
  }

  async function onSubjectFile(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    e.target.value = "";
    const target = pendingSubject;
    setPendingSubject(null);
    if (!file || !target) return;
    try {
      const res = await uploadSubject.mutateAsync({
        testId: test.id,
        subjectId: target.id,
        file,
      });
      setOutcome({
        title: `${target.name} uploaded from ${file.name}`,
        matched: res.matched,
        absent: res.absent,
        review: res.unmatched,
        notes: res.errors,
      });
      toast.success(`${target.name} uploaded`, `${res.matched} matched`);
    } catch (err) {
      toast.error("Upload failed", apiErrorMessage(err, "Check the CSV and try again."));
    }
  }

  async function onFile(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    e.target.value = ""; // allow re-uploading the same file
    if (!file) return;
    try {
      const res = await upload.mutateAsync({ testId: test.id, file });
      setOutcome({
        title: `Uploaded ${file.name}`,
        matched: res.matched,
        absent: res.absent,
        review: res.needs_review,
        notes: res.duplicates ?? [],
      });
      toast.success("Result uploaded", `${res.matched} matched`);
    } catch (err) {
      toast.error("Upload failed", apiErrorMessage(err, "Check the CSV and try again."));
    }
  }

  async function onAnswerKey(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    try {
      await uploadKey.mutateAsync({ testId: test.id, file });
      toast.success("Answer key saved", file.name);
    } catch (err) {
      toast.error("Upload failed", apiErrorMessage(err, "Could not save the answer key."));
    }
  }

  async function onDismiss(r: ReviewRow) {
    try {
      await dismissReview.mutateAsync({ testId: test.id, reviewId: r.id });
    } catch (err) {
      toast.error("Could not dismiss", apiErrorMessage(err, "Try again."));
    }
  }

  const hasResults =
    !!rl && (rl.ranked.length > 0 || rl.absentees.length > 0 || rl.needs_review.length > 0);

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center gap-2">
        <input
          ref={fileRef}
          type="file"
          accept=".csv,text/csv"
          onChange={onFile}
          className="hidden"
        />
        <input
          ref={keyRef}
          type="file"
          onChange={onAnswerKey}
          className="hidden"
        />
        <input
          ref={subjectFileRef}
          type="file"
          accept=".csv,text/csv"
          onChange={onSubjectFile}
          className="hidden"
        />
        {perSubject ? (
          // One upload button per subject (Test Portal per-subject flow), plus a
          // sample of the expected Name/PRN/Marks CSV.
          <>
            {subjects.map((s) => (
              <Button
                key={s.subject_id}
                size="sm"
                variant="outline"
                disabled={uploadSubject.isPending}
                onClick={() => {
                  setPendingSubject({ id: s.subject_id, name: s.subject_name });
                  subjectFileRef.current?.click();
                }}
              >
                {`Upload ${s.subject_name} CSV`}
              </Button>
            ))}
            <Button
              size="sm"
              variant="ghost"
              title="Download a sample marks CSV (Student Name, PRN, Marks) — one file per subject"
              render={<a href="/subject-marks-sample.csv" download="subject-marks-sample.csv" />}
            >
              Sample CSV
            </Button>
          </>
        ) : (
          <>
            <Button size="sm" onClick={() => fileRef.current?.click()} disabled={upload.isPending}>
              {upload.isPending ? "Uploading…" : "Upload ZipGrade CSV"}
            </Button>
            <Button
              size="sm"
              variant="ghost"
              title="Download a sample ZipGrade export to see the expected format"
              render={<a href="/zipgrade-sample.csv" download="zipgrade-sample.csv" />}
            >
              Sample CSV
            </Button>
          </>
        )}
        <Button
          size="sm"
          variant="outline"
          disabled={!rl || rl.ranked.length === 0 || download.isPending}
          onClick={() => download.mutate({ testId: test.id, format: "pdf" })}
        >
          Download PDF
        </Button>
        <Button
          size="sm"
          variant="outline"
          disabled={!rl || rl.ranked.length === 0 || download.isPending}
          onClick={() => download.mutate({ testId: test.id, format: "xlsx" })}
        >
          Download Excel
        </Button>
        <span className="mx-1 h-4 w-px bg-border" aria-hidden />
        <Button
          size="sm"
          variant="outline"
          onClick={() => keyRef.current?.click()}
          disabled={uploadKey.isPending}
        >
          {uploadKey.isPending
            ? "Uploading…"
            : test.answer_key_file
              ? "Replace answer key"
              : "Upload answer key"}
        </Button>
        {test.answer_key_file && (
          <Button
            size="sm"
            variant="ghost"
            onClick={() => downloadKey.mutate({ testId: test.id })}
            disabled={downloadKey.isPending}
          >
            Answer key
          </Button>
        )}
        <DropdownMenu>
          <DropdownMenuTrigger
            render={
              <Button size="sm" variant="ghost" aria-label="More actions">
                More ▾
              </Button>
            }
          />
          <DropdownMenuContent align="start">
            <DropdownMenuItem
              destructive
              disabled={!hasResults || clearResults.isPending}
              onClick={() => setConfirmClear(true)}
            >
              Clear uploaded results
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
        {rl && rl.needs_review.length > 0 && (
          <Badge variant="warning" className="ml-auto">
            {rl.needs_review.length} row{rl.needs_review.length === 1 ? "" : "s"} need review
          </Badge>
        )}
      </div>

      {outcome && <UploadOutcomeBanner outcome={outcome} onClose={() => setOutcome(null)} />}

      {rl && hasResults && <ResultStats rankList={rl} />}

      {/* Unmatched rows — actionable so the admin can assign each to a student. */}
      {rl && rl.needs_review.length > 0 && (
        <Card size="sm" className="border-warning/40">
          <CardContent className="flex flex-col gap-2">
            <p className="text-sm font-medium">Needs review</p>
            <p className="text-xs text-muted-foreground">
              These scanned rows didn&apos;t match a student in this batch (a PRN
              typo, or a student who sat the test outside their batch). Assign each
              to the right student to add their mark, or dismiss a sheet that
              shouldn&apos;t count.
            </p>
            <div className="flex max-h-72 flex-col divide-y overflow-y-auto rounded-lg border">
              {rl.needs_review.map((r) => (
                <div
                  key={r.id}
                  className="flex items-center justify-between gap-2 px-3 py-2 text-sm"
                >
                  <span className="min-w-0 truncate">
                    <span className="tabular-nums text-muted-foreground">
                      {r.csv_prn || "— no PRN —"}
                    </span>
                    {r.csv_name ? <span className="ml-2">{r.csv_name}</span> : null}
                  </span>
                  <span className="flex shrink-0 gap-1">
                    <Button size="xs" variant="outline" onClick={() => setResolving(r)}>
                      Resolve
                    </Button>
                    <Button
                      size="xs"
                      variant="ghost"
                      disabled={dismissReview.isPending}
                      onClick={() => onDismiss(r)}
                      aria-label={`Dismiss ${r.csv_name || r.csv_prn || "row"}`}
                    >
                      Dismiss
                    </Button>
                  </span>
                </div>
              ))}
            </div>
          </CardContent>
        </Card>
      )}

      {query.isLoading ? (
        <TableSkeleton rows={6} />
      ) : query.isError ? (
        <p className="text-sm text-destructive">Failed to load the rank list.</p>
      ) : !rl || (rl.ranked.length === 0 && rl.absentees.length === 0) ? (
        <Card size="sm">
          <CardContent>
            <p className="text-sm text-muted-foreground">
              No results yet.{" "}
              {perSubject
                ? "Upload each subject's marks CSV to build the rank list."
                : "Upload the ZipGrade CSV to build the rank list."}
            </p>
          </CardContent>
        </Card>
      ) : (
        <>
        {(multiBatch || tieText) && (
          <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted-foreground">
            {multiBatch && (
              <span className="flex flex-wrap items-center gap-1">
                Batches:
                {rl.batches?.map((b) => (
                  <BatchPill key={b.batch_id} row={{ batch_name: b.name, batch_color: b.color }} />
                ))}
              </span>
            )}
            {tieText && <span>Equal totals share the same rank; listed by {tieText}.</span>}
          </div>
        )}
        <div className="rounded-xl border ring-1 ring-foreground/10 overflow-hidden">
          <Table stickyHeader containerClassName="max-h-[65vh]">
            <TableHeader>
              <TableRow>
                <TableHead className="w-14 text-right">Rank</TableHead>
                <TableHead>PRN</TableHead>
                <TableHead>Student</TableHead>
                {subjects.map((s) => (
                  <TableHead key={s.subject_id} className="text-right">
                    {withMax(s.subject_name, s.total_marks)}
                  </TableHead>
                ))}
                <TableHead className="text-right">
                  {withMax(perSubject ? "Total" : "Marks", rl.total_marks)}
                </TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {rl.ranked.map((r) => (
                <TableRow key={r.student_id}>
                  <TableCell className="text-right font-semibold tabular-nums">
                    {r.rank}
                  </TableCell>
                  <TableCell className="tabular-nums text-sm text-muted-foreground">
                    {r.prn || "—"}
                  </TableCell>
                  <TableCell className="font-medium">
                    {r.name}
                    {multiBatch && <BatchPill row={r} />}
                  </TableCell>
                  {subjects.map((s) => {
                    const v = r.subject_marks?.[s.subject_name];
                    return (
                      <TableCell
                        key={s.subject_id}
                        className="text-right tabular-nums text-sm"
                        style={scaleStyle(v, subjectBounds.get(s.subject_name))}
                      >
                        {v == null ? "—" : v}
                      </TableCell>
                    );
                  })}
                  <TableCell
                    className="text-right tabular-nums"
                    style={scaleStyle(r.marks_obtained, totalBounds)}
                  >
                    {r.marks_obtained ?? 0} / {rl.total_marks}
                  </TableCell>
                </TableRow>
              ))}
              {rl.absentees.map((r) => (
                <TableRow key={r.student_id} className="bg-destructive/5">
                  <TableCell className="text-right text-muted-foreground">—</TableCell>
                  <TableCell className="tabular-nums text-sm text-muted-foreground">
                    {r.prn || "—"}
                  </TableCell>
                  <TableCell className="font-medium">
                    {r.name}
                    {multiBatch && <BatchPill row={r} />}
                  </TableCell>
                  {subjects.map((s) => (
                    <TableCell key={s.subject_id} className="text-right text-muted-foreground">
                      —
                    </TableCell>
                  ))}
                  <TableCell className="text-right">
                    <Badge variant="destructive">ABSENT</Badge>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
        </>
      )}

      <ConfirmDialog
        open={confirmClear}
        onOpenChange={setConfirmClear}
        title="Clear uploaded results?"
        description={`Removes every mark, absentee and review row for “${test.name}” so you can upload a corrected file. The test itself and its answer key stay.`}
        confirmLabel="Clear results"
        destructive
        onConfirm={async () => {
          await clearResults.mutateAsync({ testId: test.id });
          setOutcome(null);
          toast.success("Results cleared", test.name);
        }}
      />

      <ResolveReviewDialog
        key={resolving?.id ?? "none"}
        branchId={branchId}
        testId={test.id}
        review={resolving}
        open={resolving !== null}
        onOpenChange={(o) => {
          if (!o) setResolving(null);
        }}
      />
    </div>
  );
}

function UploadOutcomeBanner({
  outcome,
  onClose,
}: {
  outcome: UploadOutcome;
  onClose: () => void;
}) {
  // Nothing matched → almost always the wrong test/batch or an ID problem; say
  // so plainly instead of leaving a wall of "needs review" rows.
  const nothingMatched = outcome.matched === 0 && outcome.review > 0;
  const tone = nothingMatched
    ? "border-destructive/40 bg-destructive/5"
    : outcome.review > 0 || outcome.notes.length > 0
      ? "border-warning/40 bg-warning/5"
      : "border-success/40 bg-success/5";
  return (
    <div role="status" className={`flex flex-col gap-1.5 rounded-lg border px-3 py-2 text-sm ${tone}`}>
      <div className="flex items-start justify-between gap-2">
        <p className="min-w-0 break-words font-medium">{outcome.title}</p>
        <Button size="xs" variant="ghost" onClick={onClose} aria-label="Dismiss upload summary">
          ✕
        </Button>
      </div>
      <p className="tabular-nums">
        <strong>{outcome.matched}</strong> matched · <strong>{outcome.absent}</strong> absent ·{" "}
        <strong>{outcome.review}</strong> to review
      </p>
      {nothingMatched && (
        <p className="text-destructive">
          No row matched a student in this test&apos;s batch. Check you picked the
          right test, and that the sheets carry the students&apos; PRNs (ZipGrade
          Student ID).
        </p>
      )}
      {outcome.notes.length > 0 && (
        <ul className="list-disc pl-5 text-xs text-muted-foreground">
          {outcome.notes.slice(0, 8).map((n) => (
            <li key={n}>{n}</li>
          ))}
          {outcome.notes.length > 8 && <li>…and {outcome.notes.length - 8} more</li>}
        </ul>
      )}
    </div>
  );
}
