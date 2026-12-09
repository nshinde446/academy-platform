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
  MAX_DAYS_AHEAD,
  REASON_MAX,
  addDays,
  ddmmyyyy,
  localToday,
  time12h,
  validateNotice,
  type LateArrivalNotice,
  type MyLateArrivals,
} from "@/lib/late-arrival";

function nowHHMM(): string {
  const d = new Date();
  return `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
}

// Staff portal → Late Arrival (Prior Intimation spec §2). Tell the office in
// advance that you'll be late: date, expected time and a required reason. The
// admin is notified straight away. A late fine still applies by the normal
// rules; HR sees your reason and decides to keep or waive it.
export default function LateArrivalPage() {
  const router = useRouter();
  const toast = useToast();
  const today = localToday();

  const [data, setData] = useState<MyLateArrivals | null>(null);
  const [loading, setLoading] = useState(true);
  const [tick, setTick] = useState(0);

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

  const existing = data?.upcoming.find((n) => n.date === date) ?? null;

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    const err = validateNotice({ date, time, reason }, today, nowHHMM());
    setFormError(err ?? "");
    if (err) return;
    setSubmitting(true);
    try {
      await apiClient.post("/api/v1/me/late-arrivals", {
        date,
        expected_arrival: time,
        reason: reason.trim(),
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
          <h1 className="text-xl font-semibold leading-tight">Late Arrival</h1>
          <p className="text-sm text-muted-foreground">
            Running late? Let the office know in advance. Need the whole day off?{" "}
            <Link href="/my-day/leave" className="underline">Apply for leave</Link> instead.
          </p>
        </div>
      </div>

      <div className="grid gap-4 lg:grid-cols-[minmax(0,22rem)_1fr]">
        <Card>
          <CardContent className="pt-5">
            <form onSubmit={onSubmit} className="flex flex-col gap-4" noValidate>
              <h2 className="text-sm font-semibold">Inform late arrival</h2>
              <div className="flex flex-col gap-2">
                <Label htmlFor="la_date">Date</Label>
                <Input id="la_date" type="date" min={today} max={addDays(today, MAX_DAYS_AHEAD)}
                  value={date} onChange={(e) => setDate(e.target.value)} required />
              </div>
              <div className="flex flex-col gap-2">
                <Label htmlFor="la_time">Expected arrival time</Label>
                <Input id="la_time" type="time" value={time}
                  onChange={(e) => setTime(e.target.value)} required />
              </div>
              <div className="flex flex-col gap-2">
                <Label htmlFor="la_reason">Reason / remark</Label>
                <textarea
                  id="la_reason"
                  rows={3}
                  className="rounded-md border border-input bg-background px-3 py-2 text-sm"
                  placeholder="e.g. Vehicle breakdown on the way"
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
                  You already informed for this date ({time12h(existing.expected_arrival)}).
                  Submitting again updates it.
                </p>
              )}
              {formError && <p className="text-sm text-destructive" role="alert">{formError}</p>}
              <p className="text-xs text-muted-foreground">
                A late fine still applies as per the rules. Your reason is shown to HR,
                who decide whether to keep or waive it.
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
              <p className="text-sm text-muted-foreground">No upcoming late arrival notices.</p>
            ) : (
              data.upcoming.map((n) => (
                <Card key={n.id}>
                  <CardContent className="flex items-start justify-between gap-3 pt-4">
                    <div className="min-w-0">
                      <div className="text-sm font-medium">
                        {n.date === today ? "Today" : ddmmyyyy(n.date)} · by {time12h(n.expected_arrival)}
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
                      {ddmmyyyy(n.date)} · expected {time12h(n.expected_arrival)}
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
        description="The office will be told that you cancelled your late arrival notice."
        confirmLabel="Cancel notice"
        onConfirm={confirmCancel}
      />
    </div>
  );
}
