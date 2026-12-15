"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useToast } from "@/components/ui/toast";
import apiClient, { apiErrorMessage } from "@/services/api-client";
import { ddmmyyyy, time12h } from "@/lib/late-arrival";
import {
  FIRST_LECTURE_REASON_MAX,
  validateFirstLecture,
  type FirstLectureDay,
  type MyFirstLecture,
} from "@/lib/first-lecture";

function nowHHMM(): string {
  const d = new Date();
  return `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
}

function dayName(iso: string, today: string): string {
  if (iso === today) return "Today";
  const d = new Date(`${iso}T00:00:00Z`);
  return `${d.toLocaleDateString("en-IN", { weekday: "short", timeZone: "UTC" })} ${ddmmyyyy(iso)}`;
}

// Staff portal → First Lecture (DOC-20261212 §5). When a day's schedule differs
// from the regular timetable, the teacher sets that day's First Lecture Time.
// The late fine is judged against it and it is the "First Lecture Time" in the
// Late Fine Report. Locked for today once the current first lecture time passes.
export default function FirstLecturePage() {
  const router = useRouter();
  const toast = useToast();
  const [data, setData] = useState<MyFirstLecture | null>(null);
  const [loading, setLoading] = useState(true);
  const [tick, setTick] = useState(0);
  const [editing, setEditing] = useState<FirstLectureDay | null>(null);
  const [time, setTime] = useState("");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [formError, setFormError] = useState("");

  useEffect(() => {
    let on = true;
    (async () => {
      try {
        const r = await apiClient.get<MyFirstLecture>("/api/v1/me/first-lecture", { params: { days: 7 } });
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

  function startEdit(d: FirstLectureDay) {
    setEditing(d);
    setTime(d.set_time ?? d.regular_time ?? "");
    setReason(d.reason ?? "");
    setFormError("");
  }

  async function save(e: React.FormEvent) {
    e.preventDefault();
    if (!editing || !data) return;
    const err = validateFirstLecture({ date: editing.date, time }, data.today, nowHHMM());
    setFormError(err ?? "");
    if (err) return;
    setBusy(true);
    try {
      await apiClient.put("/api/v1/me/first-lecture", {
        date: editing.date,
        first_lecture_time: time,
        reason: reason.trim() || null,
      });
      toast.success("First lecture time saved", "The office has been notified.");
      setEditing(null);
      setTick((t) => t + 1);
    } catch (err2) {
      setFormError(apiErrorMessage(err2, "Could not save. Try again."));
    } finally {
      setBusy(false);
    }
  }

  async function clear(d: FirstLectureDay) {
    setBusy(true);
    try {
      await apiClient.delete(`/api/v1/me/first-lecture/${d.date}`);
      toast.success("Back to the regular timetable");
      setEditing(null);
      setTick((t) => t + 1);
    } catch (err) {
      toast.error("Could not remove", apiErrorMessage(err, "Try again."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="text-xl font-semibold leading-tight">First Lecture Time</h1>
        <p className="text-sm text-muted-foreground">
          Is your first lecture at a different time than usual on a day? Set it here before
          it starts. Your late arrival for that day is judged against this time, and it is
          shown as the First Lecture Time in the Late Fine Report.
        </p>
      </div>

      {loading ? (
        <p className="text-sm text-muted-foreground">Loading…</p>
      ) : !data ? (
        <p className="text-sm text-destructive">Could not load your days.</p>
      ) : (
        <>
          <section className="flex flex-col gap-2">
            <h2 className="text-sm font-semibold">Today and the next 7 days</h2>
            <div className="overflow-x-auto rounded-md border">
              <table className="w-full min-w-[32rem] text-sm">
                <thead className="bg-muted/50 text-left text-xs text-muted-foreground">
                  <tr>
                    <th className="px-3 py-2 font-medium">Day</th>
                    <th className="px-3 py-2 font-medium">Timetable</th>
                    <th className="px-3 py-2 font-medium">Set by you</th>
                    <th className="px-3 py-2 font-medium">Used for the day</th>
                    <th className="px-3 py-2" />
                  </tr>
                </thead>
                <tbody>
                  {data.upcoming.map((d) => (
                    <tr key={d.date} className="border-t">
                      <td className="px-3 py-2 font-medium">{dayName(d.date, data.today)}</td>
                      <td className="px-3 py-2">{d.regular_time ? time12h(d.regular_time) : "No lecture"}</td>
                      <td className="px-3 py-2">
                        {d.set_time ? (
                          <span title={d.reason ?? undefined}>{time12h(d.set_time)}</span>
                        ) : (
                          <span className="text-muted-foreground">—</span>
                        )}
                      </td>
                      <td className="px-3 py-2 font-semibold">
                        {d.effective_time ? time12h(d.effective_time) : "—"}
                      </td>
                      <td className="px-3 py-2 text-right">
                        {d.can_change ? (
                          <div className="flex justify-end gap-2">
                            <Button size="sm" variant="secondary" onClick={() => startEdit(d)}>
                              {d.set_time ? "Change" : "Set"}
                            </Button>
                            {d.set_time && (
                              <Button size="sm" variant="ghost" disabled={busy} onClick={() => clear(d)}>
                                Remove
                              </Button>
                            )}
                          </div>
                        ) : (
                          <span className="text-xs text-muted-foreground">Locked</span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          {editing && (
            <Card>
              <CardContent className="pt-5">
                <form onSubmit={save} className="flex max-w-md flex-col gap-4" noValidate>
                  <h2 className="text-sm font-semibold">
                    First lecture on {dayName(editing.date, data.today)}
                    {editing.regular_time ? ` (timetable ${time12h(editing.regular_time)})` : ""}
                  </h2>
                  <div className="flex flex-col gap-2">
                    <Label htmlFor="fl_time">First lecture time</Label>
                    <Input id="fl_time" type="time" value={time} onChange={(e) => setTime(e.target.value)} required />
                  </div>
                  <div className="flex flex-col gap-2">
                    <Label htmlFor="fl_reason">Reason (optional)</Label>
                    <Input
                      id="fl_reason"
                      maxLength={FIRST_LECTURE_REASON_MAX}
                      placeholder="e.g. Batch timing changed today"
                      value={reason}
                      onChange={(e) => setReason(e.target.value)}
                    />
                  </div>
                  {formError && (
                    <p className="text-sm text-destructive" role="alert">
                      {formError}
                    </p>
                  )}
                  <div className="flex gap-2">
                    <Button type="submit" disabled={busy}>
                      {busy ? "Saving…" : "Save"}
                    </Button>
                    <Button type="button" variant="secondary" onClick={() => setEditing(null)}>
                      Close
                    </Button>
                  </div>
                </form>
              </CardContent>
            </Card>
          )}

          {data.past.length > 0 && (
            <section className="flex flex-col gap-2">
              <h2 className="text-sm font-semibold">Set in the last 30 days</h2>
              <ul className="flex flex-col divide-y rounded-md border">
                {data.past.map((d) => (
                  <li key={d.date} className="flex flex-wrap justify-between gap-2 px-3 py-2 text-sm">
                    <span>{ddmmyyyy(d.date)}</span>
                    <span>
                      {time12h(d.set_time)}
                      {d.regular_time ? (
                        <span className="text-muted-foreground"> (timetable {time12h(d.regular_time)})</span>
                      ) : null}
                    </span>
                  </li>
                ))}
              </ul>
            </section>
          )}
        </>
      )}
    </div>
  );
}
