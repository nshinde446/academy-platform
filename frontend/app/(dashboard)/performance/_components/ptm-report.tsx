"use client";

import { Badge } from "@/components/ui/badge";
import { Card, CardContent } from "@/components/ui/card";
import type { FlagColor, PtmReportBody } from "../_schemas/performance";
import { FLAG_META } from "../_lib/ptm";
import { ComboChart, LineChart } from "./charts";
import { fmtDate, marksText, pctText, shortDate } from "./shared";

export function FlagBadge({ color }: { color: FlagColor | null | undefined }) {
  if (!color) return null;
  const m = FLAG_META[color];
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-xs font-medium ${m.className}`}>
      <span className={`size-2 rounded-full ${m.dot}`} aria-hidden />
      {m.label}
    </span>
  );
}

function Stat({ label, value, sub, big }: { label: string; value: React.ReactNode; sub?: React.ReactNode; big?: boolean }) {
  return (
    <div>
      <div className="text-xs uppercase tracking-wide text-muted-foreground">{label}</div>
      <div className={`${big ? "text-4xl" : "text-2xl"} font-semibold tabular-nums`}>{value}</div>
      {sub && <div className="text-xs text-muted-foreground">{sub}</div>}
    </div>
  );
}

/** Attendance vs marks: weekly class-attendance bars + marks line. */
function AvmChart({ r, height }: { r: PtmReportBody; height?: number }) {
  const pts = r.attendance_vs_marks.points;
  if (r.attendance.class) {
    return (
      <ComboChart
        labels={pts.map((p) => shortDate(p.date) || p.name)}
        bars={pts.map((p) => p.week_class_attendance_pct ?? null)}
        line={pts.map((p) => p.pct)}
        barName="Class attendance that week %"
        lineName="Marks %"
        height={height}
        ariaLabel="Attendance and marks by test"
      />
    );
  }
  return (
    <LineChart
      labels={pts.map((p) => shortDate(p.date) || p.name)}
      series={[{ name: "Marks %", values: pts.map((p) => p.pct) }]}
      height={height}
      ariaLabel="Marks by test"
    />
  );
}

function Standing({ r, parent }: { r: PtmReportBody; parent: boolean }) {
  const s = r.standing;
  const att = r.attendance;
  return (
    <div className="flex flex-wrap gap-x-10 gap-y-4">
      <Stat
        big={parent}
        label="Rank in batch"
        value={s?.rank ? <>{s.rank}<span className="text-base font-normal text-muted-foreground"> of {s.of}</span></> : "—"}
        sub={s && !s.rank ? (parent ? "Not ranked this period" : s.remarks ?? "Unranked") : undefined}
      />
      <Stat big={parent} label={r.mode === "B" ? "Average %" : "Overall %"} value={pctText(s?.pct)} />
      <Stat big={parent} label="Batch average" value={pctText(s?.batch_avg_pct)} />
      <Stat big={parent} label="Tests attended" value={`${att.tests_attended}/${att.tests_conducted}`} />
      <Stat big={parent} label="Progress" value={<span className="text-xl">{r.insight.status}</span>} />
    </div>
  );
}

function Top3({ r }: { r: PtmReportBody }) {
  const t = r.standing?.top3 ?? [];
  if (!t.length) return null;
  return (
    <p className="text-sm text-muted-foreground">
      Top of the batch:{" "}
      {t.map((x) => `#${x.rank}${x.name ? ` ${x.name}` : ""} ${pctText(x.pct)}`).join(" · ")}
    </p>
  );
}

function AttendanceBlock({ r, parent }: { r: PtmReportBody; parent: boolean }) {
  const a = r.attendance;
  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap gap-x-10 gap-y-3">
        {a.class && (
          <Stat
            big={parent}
            label="Class attendance"
            value={pctText(a.class.pct)}
            sub={`${a.class.present} present · ${a.class.absent} absent days`}
          />
        )}
        <Stat big={parent} label="Test attendance" value={pctText(a.test_attendance_pct)} />
      </div>
      {r.attendance_vs_marks.points.some((p) => p.pct !== null) && <AvmChart r={r} height={parent ? 260 : 220} />}
      {r.attendance_vs_marks.sentence && (
        <p className={parent ? "text-xl font-medium" : "text-sm font-medium"}>{r.attendance_vs_marks.sentence}</p>
      )}
      {a.missed.length > 0 && (
        <p className="text-sm text-muted-foreground">
          Missed tests: {a.missed.map((m) => `${m.name} (${fmtDate(m.date)})`).join(", ")}
        </p>
      )}
    </div>
  );
}

function TestsTable({ r }: { r: PtmReportBody }) {
  if (!r.tests.length) return null;
  return (
    <div className="overflow-x-auto rounded-md border">
      <table className={`w-full text-sm ${r.compact ? "text-xs" : ""}`}>
        <thead className="bg-muted text-xs">
          <tr>
            <th className="px-2 py-1.5 text-left">Test</th>
            <th className="px-2 py-1.5 text-left">Date</th>
            <th className="px-2 py-1.5 text-right">Marks</th>
            <th className="px-2 py-1.5 text-right">%</th>
            <th className="px-2 py-1.5 text-right">Batch avg</th>
            <th className="px-2 py-1.5 text-right">Rank</th>
          </tr>
        </thead>
        <tbody>
          {r.tests.map((t) => (
            <tr key={t.test_id} className="border-t">
              <td className="px-2 py-1.5">{t.name}</td>
              <td className="px-2 py-1.5 text-muted-foreground">{fmtDate(t.date)}</td>
              {t.attended ? (
                <>
                  <td className="px-2 py-1.5 text-right tabular-nums">
                    {marksText(t.marks)}/{marksText(t.max_marks)}
                  </td>
                  <td className="px-2 py-1.5 text-right tabular-nums">{pctText(t.pct)}</td>
                </>
              ) : (
                <>
                  <td className="px-2 py-1.5 text-right italic text-muted-foreground">AB</td>
                  <td className="px-2 py-1.5 text-right italic text-muted-foreground">AB</td>
                </>
              )}
              <td className="px-2 py-1.5 text-right tabular-nums text-muted-foreground">{pctText(t.batch_avg_pct)}</td>
              <td className="px-2 py-1.5 text-right tabular-nums">{t.rank ? `${t.rank}/${t.of}` : "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function SubjectCharts({ r }: { r: PtmReportBody }) {
  const subs = r.subjects.filter((s) => s.points.some((p) => p.pct !== null));
  if (!subs.length) return null;
  return (
    <div className="grid gap-3 md:grid-cols-2">
      {subs.map((s) => (
        <Card key={s.subject}>
          <CardContent className="flex flex-col gap-1 p-3">
            <div className="flex items-baseline justify-between gap-2 text-sm">
              <span className="font-medium">{s.subject}</span>
              <span className="text-xs text-muted-foreground">
                {pctText(s.avg_pct)} · batch {pctText(s.batch_avg_pct)}
              </span>
            </div>
            <LineChart
              labels={s.points.map((p) => shortDate(p.date) || p.name)}
              series={[
                { name: "Student", values: s.points.map((p) => p.pct) },
                { name: "Batch avg", values: s.points.map((p) => p.batch_avg_pct ?? null) },
              ]}
              height={180}
              ariaLabel={`${s.subject} versus batch average`}
            />
          </CardContent>
        </Card>
      ))}
    </div>
  );
}

function Block({ n, title, children, parent }: { n?: number; title: string; children: React.ReactNode; parent: boolean }) {
  return (
    <Card className={parent ? "border-2" : undefined}>
      <CardContent className={`flex flex-col gap-3 ${parent ? "p-6" : "p-4"}`}>
        <h2 className={parent ? "text-2xl font-semibold" : "text-sm font-medium"}>
          {n ? `${n}. ` : ""}
          {title}
        </h2>
        {children}
      </CardContent>
    </Card>
  );
}

/** One PTM report. ``parent`` = the server-redacted Parent View (large type,
 *  three blocks, no flags/notes/other names — the API already removed them). */
export function PtmReportView({ report: r, parent = false, talkingPoint }: { report: PtmReportBody; parent?: boolean; talkingPoint?: string | null }) {
  const suggestion = parent ? r.insight.suggestion : talkingPoint || r.insight.talking_point;
  return (
    <div className={`flex flex-col gap-4 ${parent ? "text-lg" : ""}`}>
      <div className="flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
        <span>
          {r.batch.name} · {fmtDate(r.period.from)} – {fmtDate(r.period.to)}
        </span>
        <Badge variant="outline">{r.mode_label}</Badge>
      </div>
      {r.messages.length > 0 && (
        <ul className="flex flex-col gap-1 text-sm text-muted-foreground">
          {r.messages.map((m) => (
            <li key={m}>• {m}</li>
          ))}
        </ul>
      )}
      <Block n={parent ? 1 : undefined} title="Where your child stands" parent={parent}>
        <Standing r={r} parent={parent} />
        <Top3 r={r} />
      </Block>
      <Block n={parent ? 2 : undefined} title="How attendance connects to marks" parent={parent}>
        <AttendanceBlock r={r} parent={parent} />
      </Block>
      {suggestion && (
        <Block n={parent ? 3 : undefined} title={parent ? "What we suggest next" : "Talking point"} parent={parent}>
          <p className={parent ? "text-2xl" : "text-base"}>{suggestion}</p>
        </Block>
      )}
      {!parent && (
        <>
          <TestsTable r={r} />
          <SubjectCharts r={r} />
          {r.excluded_tests && r.excluded_tests.length > 0 && (
            <p className="text-xs text-[oklch(0.5_0.13_75)]">
              Left out (results not uploaded): {r.excluded_tests.map((t) => t.name).join(", ")}.
            </p>
          )}
        </>
      )}
      <p className="text-xs text-muted-foreground">
        {r.mode_note} Data as of {r.data_as_of ? new Date(r.data_as_of).toLocaleString("en-IN") : "—"}
        {r.generated_by ? ` · generated by ${r.generated_by}` : ""}.
      </p>
    </div>
  );
}
