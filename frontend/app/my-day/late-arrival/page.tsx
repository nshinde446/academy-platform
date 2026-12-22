"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useToast } from "@/components/ui/toast";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import apiClient, { apiErrorMessage } from "@/services/api-client";
import {
  DECISION_CHIP,
  DECISION_LABEL,
  KIND_LABEL,
  LATE_BACKDATE_DAYS,
  MAX_DAYS_AHEAD,
  REASON_MAX,
  addDays,
  ddmmyyyy,
  localToday,
  time12h,
  validateNotice,
  type LateArrivalNotice,
  type MyLateArrivals,
  type NoticeKind,
} from "@/lib/late-arrival";

function noticeKind(n: LateArrivalNotice): NoticeKind {
  return n.kind ?? "LATE_ARRIVAL";
}

function noticeTime(n: LateArrivalNotice): string {
  if (noticeKind(n) === "EARLY_LEAVE") return `leaving ${time12h(n.expected_arrival)}`;
  if (n.informed_after_arrival) return "reason after arriving";
  return `by ${time12h(n.expected_arrival)}`;
}

// Staff portal → Late Arrival / Early Leave (Prior Intimation spec §2,
// DOC-20261212 §4, DOC-20261221 §2). Tell the office you'll be late — in
// advance, or up to 7 days later if you forgot — or that you are leaving early: date, time and
// a required reason. The admin is notified straight away. A late fine still
// applies by the normal rules; HR sees your reason and decides to keep or waive.
export default function LateArrivalPage() {
  const router = useRouter();
  const toast = useToast();
  const today = localToday();

  const [data, setData] = useState<MyLateArrivals | null>(null);
  const [loading, setLoading] = useState(true);
  const [tick, setTick] = useState(0);

  const [kind, setKind] = useState<NoticeKind>("LATE_ARRIVAL");
  const [date, setDate] = useState(today);
  const [time, setTime] = useState("");
  const [reason, setReason] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [formError, setFormError] = useState("");
  const [toCancel, setToCancel] = useState<LateArrivalNotice | null>(null);

  useEffect(() => {
    let on = true;
    (async () => {
      try {
        const r = await apiClient.get<MyLateArrivals>("/api/v1/me/late-arrivals");
        if (on) setData(r.data);
      } catch (e) {
        if (apiErrorMessage(e, "") === "PASSWORD_CHANGE_REQUIRED") router.push("/change-password");
      } finally {
        if (on) setLoading(false);
      }
    })();
    return () => {
      on = false;
    };
  }, [tick, router]);

  const existing =
    [...(data?.upcoming ?? []), ...(data?.past ?? [])].find(
      (n) => n.date === date && noticeKind(n) === kind,
    ) ?? null;
  const early = kind === "EARLY_LEAVE";
  const backdated = !early && date < today;

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    const err = validateNotice({ date, time, reason, kind }, today);
    setFormError(err ?? "");
    if (err) return;
    setSubmitting(true);
    try {
      await apiClient.post("/api/v1/me/late-arrivals", {
        date,
        expected_arrival: time,
        reason: reason.trim(),
        kind,
      });
      toast.success(existing ? "Notice updated" : "Office informed", "The admin has been notified.");
      setTime("");
      setReason("");
      setTick((t) => t + 1);
    } catch (err2) {
      setFormError(apiErrorMessage(err2, "Could not submit. Try again."));
    } finally {
      setSubmitting(false);
    }
  }

  async function confirmCancel() {
    if (!toCancel) return;
    try {
      await apiClient.delete(`/api/v1/me/late-arrivals/${toCancel.id}`);
      toast.success("Notice cancelled");
      setTick((t) => t + 1);
    } catch (err) {
      toast.error("Could not cancel", apiErrorMessage(err, "Try again."));
    } finally {
      setToCancel(null);
    }
  }

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold leading-tight">Late Arrival &amp; Early Leave</h1>
          <p className="text-sm text-muted-foreground">
            Running late or leaving early? Let the office know — in advance, or for a
            late arrival you forgot to report, up to {LATE_BACKDATE_DAYS} days later. Need the whole day off?{" "}
            <Link href="/my-day/leave" className="underline">Apply for leave</Link> instead.
          </p>
        </div>
      </div>

      <div className="grid gap-4 lg:grid-cols-[minmax(0,22rem)_1fr]">
        <Card>
          <CardContent className="pt-5">
            <form onSubmit={onSubmit} className="flex flex-col gap-4" noValidate>
              <div role="radiogroup" aria-label="Notice type" className="grid grid-cols-2 gap-1 rounded-md bg-muted p-1">
                {(["LATE_ARRIVAL", "EARLY_LEAVE"] as const).map((k) => (
                  <button
                    key={k}
                    type="button"
                    role="radio"
                    aria-checked={kind === k}
                    onClick={() => {
                      setKind(k);
                      setFormError("");
                    }}
                    className={`rounded px-2 py-1.5 text-sm font-medium transition-colors ${
                      kind === k ? "bg-background shadow-sm" : "text-muted-foreground hover:text-foreground"
                    }`}
                  >
                    {KIND_LABEL[k]}
                  </button>
                ))}
              </div>
              <div className="flex flex-col gap-2">
                <Label htmlFor="la_date">Date</Label>
                <Input id="la_date" type="date"
                  min={early ? today : addDays(today, -LATE_BACKDATE_DAYS)}
                  max={addDays(today, MAX_DAYS_AHEAD)}
                  value={date} onChange={(e) => setDate(e.target.value)} required />
              </div>
              <div className="flex flex-col gap-2">
                <Label htmlFor="la_time">
                  {early ? "Leaving time" : backdated ? "Late arrival time" : "Arrival time"}
                </Label>
                <Input id="la_time" type="time" value={time}
                  onChange={(e) => setTime(e.target.value)} required />
              </div>
              <div className="flex flex-col gap-2">
                <Label htmlFor="la_reason">Reason / remark</Label>
                <textarea
                  id="la_reason"
                  rows={3}
                  className="rounded-md border border-input bg-background px-3 py-2 text-sm"
                  placeholder={early ? "e.g. Child unwell, school called" : "e.g. Vehicle breakdown on the way"}
                  maxLength={REASON_MAX}
                  value={reason}
                  onChange={(e) => setReason(e.target.value)}
                  required
                />
                <span className="text-right text-[11px] text-muted-foreground">
                  {reason.trim().length}/{REASON_MAX}
                </span>
              </div>
              {existing && (
                <p className="rounded-md bg-amber-500/10 px-3 py-2 text-xs text-amber-800 dark:text-amber-200">
                  You already informed for this date ({noticeTime(existing)}).
                  Submitting again updates it.
                </p>
              )}
              {formError && <p className="text-sm text-destructive" role="alert">{formError}</p>}
              <p className="text-xs text-muted-foreground">
                {early
                  ? "The office is told when you leave and why."
                  : `Late and forgot to inform? Pick the date — today or up to ${LATE_BACKDATE_DAYS} days back — and enter the time you arrived. A late fine still applies as per the rules; HR sees your reason and decides whether to keep or waive it.`}
              </p>
              <Button type="submit" disabled={submitting}>
                {submitting ? "Sending…" : existing ? "Update notice" : "Inform office"}
              </Button>
            </form>
          </CardContent>
        </Card>

        <div className="flex flex-col gap-5">
          <section className="flex flex-col gap-2">
            <h2 className="text-sm font-semibold">Upcoming</h2>
            {loading ? (
              <p className="text-sm text-muted-foreground">Loading…</p>
            ) : !data || data.upcoming.length === 0 ? (
              <p className="text-sm text-muted-foreground">No notices for today or later.</p>
            ) : (
              data.upcoming.map((n) => (
                <Card key={n.id}>
                  <CardContent className="flex items-start justify-between gap-3 pt-4">
                    <div className="min-w-0">
                      <div className="text-sm font-medium">
                        {KIND_LABEL[noticeKind(n)]} · {n.date === today ? "Today" : ddmmyyyy(n.date)} ·{" "}
                        {noticeTime(n)}
                      </div>
                      <div className="break-words text-xs text-muted-foreground">{n.reason}</div>
                    </div>
                    {n.can_cancel && (
                      <Button variant="secondary" size="sm" onClick={() => setToCancel(n)}>
                        Cancel
                      </Button>
                    )}
                  </CardContent>
                </Card>
              ))
            )}
          </section>

          <section className="flex flex-col gap-2">
            <h2 className="text-sm font-semibold">Past notices</h2>
            {!loading && data && data.past.length === 0 && (
              <p className="text-sm text-muted-foreground">None in the last 60 days.</p>
            )}
            {data?.past.map((n) => (
              <Card key={n.id}>
                <CardContent className="flex items-start justify-between gap-3 pt-4">
                  <div className="min-w-0">
                    <div className="text-sm font-medium">
                      {KIND_LABEL[noticeKind(n)]} · {ddmmyyyy(n.date)} · {noticeTime(n)}
                    </div>
                    <div className="break-words text-xs text-muted-foreground">
                      {n.reason}
                      {n.fine_decision_note ? ` · HR note: ${n.fine_decision_note}` : ""}
                    </div>
                  </div>
                  {n.fine_decision && (
                    <span className={`shrink-0 rounded-full px-2 py-0.5 text-[11px] font-medium ${DECISION_CHIP[n.fine_decision]}`}>
                      {DECISION_LABEL[n.fine_decision]}
                    </span>
                  )}
                </CardContent>
              </Card>
            ))}
          </section>
        </div>
      </div>

      <ConfirmDialog
        open={!!toCancel}
        onOpenChange={(o) => !o && setToCancel(null)}
        title="Cancel this notice?"
        description="The office will be told that you cancelled this notice."
        confirmLabel="Cancel notice"
        onConfirm={confirmCancel}
      />
    </div>
  );
}
