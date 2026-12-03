"use client";

import Link from "next/link";
import type { ReactNode } from "react";
import { AlertTriangle, ArrowDownRight, ArrowRight, ArrowUpRight } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import type { DataWarning, EffectivePolicy, Trend } from "../_schemas/performance";

export function localISO(d: Date): string {
  return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
}

export function fmtDate(iso: string | null | undefined): string {
  if (!iso) return "—";
  const [y, m, d] = iso.slice(0, 10).split("-");
  return `${d}-${m}-${y}`;
}

export function shortDate(iso: string | null | undefined): string {
  if (!iso) return "";
  const d = new Date(`${iso.slice(0, 10)}T00:00:00`);
  return d.toLocaleDateString("en-IN", { day: "2-digit", month: "short" });
}

export function pctText(v: number | null | undefined, empty = "N/A"): string {
  return v === null || v === undefined ? empty : `${v.toFixed(1)}%`;
}

export function marksText(v: number | null | undefined): string {
  if (v === null || v === undefined) return "—";
  return Number.isInteger(v) ? String(v) : v.toFixed(1);
}

/** "AB" in grey italic — an absent test is never shown as 0 or blank. */
export function AbCell() {
  return <span className="italic text-muted-foreground">AB</span>;
}

/** Mode badge shown at the top-right of every chart card and page (PRD §2.1). */
export function ModeBadge({ policy }: { policy: Pick<EffectivePolicy, "absent_mode" | "mode_label"> & { mode_source_label?: string } }) {
  return (
    <Badge variant="outline" title={`${policy.mode_label}${policy.mode_source_label ? ` — ${policy.mode_source_label}` : ""}`}>
      Mode {policy.absent_mode}
      <span className="font-normal text-muted-foreground">{policy.absent_mode === "A" ? "· AB = 0" : "· AB excluded"}</span>
    </Badge>
  );
}

export function ModeLine({ policy }: { policy: EffectivePolicy }) {
  return (
    <p className="text-xs text-muted-foreground">
      {policy.mode_label}
      {policy.mode_source_label ? ` — ${policy.mode_source_label}` : ""}
    </p>
  );
}

export function TrendBadge({ trend }: { trend: Trend }) {
  if (!trend) return <span className="text-xs text-muted-foreground">—</span>;
  if (trend === "rising")
    return (
      <Badge variant="success">
        <ArrowUpRight className="size-3" /> Rising
      </Badge>
    );
  if (trend === "falling")
    return (
      <Badge variant="destructive">
        <ArrowDownRight className="size-3" /> Falling
      </Badge>
    );
  return (
    <Badge variant="secondary">
      <ArrowRight className="size-3" /> Flat
    </Badge>
  );
}

export function BandBadge({ band }: { band: string | null }) {
  if (!band) return <span className="text-xs text-muted-foreground">—</span>;
  const v = band === "High" ? "success" : band === "Medium" ? "warning" : "destructive";
  return <Badge variant={v}>{band}</Badge>;
}

export function ChartCard({
  title,
  policy,
  children,
  footer,
}: {
  title: string;
  policy?: EffectivePolicy;
  children: ReactNode;
  footer?: ReactNode;
}) {
  return (
    <Card>
      <CardContent className="flex flex-col gap-2 p-4">
        <div className="flex items-center justify-between gap-2">
          <h3 className="text-sm font-medium">{title}</h3>
          {policy && <ModeBadge policy={policy} />}
        </div>
        {children}
        {footer && <div className="text-xs text-muted-foreground">{footer}</div>}
      </CardContent>
    </Card>
  );
}

export function Tile({ label, value, hint, tone }: { label: string; value: ReactNode; hint?: ReactNode; tone?: "bad" | "good" }) {
  return (
    <Card>
      <CardContent className="p-4">
        <div className="text-xs text-muted-foreground">{label}</div>
        <div className={`mt-1 text-2xl font-semibold tabular-nums ${tone === "bad" ? "text-destructive" : tone === "good" ? "text-[var(--success)]" : ""}`}>
          {value}
        </div>
        {hint && <div className="mt-0.5 text-xs text-muted-foreground">{hint}</div>}
      </CardContent>
    </Card>
  );
}

/** Void tests (nobody attended = results not uploaded) are excluded from every
 *  figure; tell the user so a missing upload never silently skews results. */
export function DataWarnings({ warnings }: { warnings: DataWarning[] }) {
  if (!warnings.length) return null;
  return (
    <div className="rounded-md border border-[color-mix(in_oklch,var(--warning)_40%,white)] bg-[color-mix(in_oklch,var(--warning)_8%,white)] p-3 text-sm">
      <div className="flex items-center gap-2 font-medium">
        <AlertTriangle className="size-4 text-[oklch(0.55_0.13_75)]" />
        {warnings.length === 1 ? "1 test is left out of these figures" : `${warnings.length} tests are left out of these figures`}
      </div>
      <ul className="mt-1.5 flex flex-col gap-0.5 pl-6 text-xs text-muted-foreground">
        {warnings.map((w) => (
          <li key={w.test_id}>
            <span className="font-medium text-foreground">{w.test_name}</span>
            {w.date ? ` (${fmtDate(w.date)})` : ""} — {w.reason}.{" "}
            <Link href="/test-portal" className="underline underline-offset-2">
              Open Test Portal
            </Link>
          </li>
        ))}
      </ul>
    </div>
  );
}

const PRESETS: { label: string; months: number }[] = [
  { label: "1 month", months: 1 },
  { label: "3 months", months: 3 },
  { label: "6 months", months: 6 },
  { label: "12 months", months: 12 },
];

export function presetRange(months: number): { from: string; to: string } {
  const to = new Date();
  const from = new Date(to);
  from.setMonth(from.getMonth() - months);
  return { from: localISO(from), to: localISO(to) };
}

export function PeriodFilter({
  from,
  to,
  onChange,
}: {
  from: string;
  to: string;
  onChange: (r: { from: string; to: string }) => void;
}) {
  return (
    <div className="flex flex-wrap items-end gap-2">
      <label className="flex flex-col gap-1 text-xs text-muted-foreground">
        From
        <Input type="date" value={from} max={to} onChange={(e) => onChange({ from: e.target.value, to })} className="h-8 w-[150px]" />
      </label>
      <label className="flex flex-col gap-1 text-xs text-muted-foreground">
        To
        <Input type="date" value={to} min={from} onChange={(e) => onChange({ from, to: e.target.value })} className="h-8 w-[150px]" />
      </label>
      <div className="flex flex-wrap gap-1">
        {PRESETS.map((p) => (
          <Button key={p.label} type="button" variant="ghost" size="sm" onClick={() => onChange(presetRange(p.months))}>
            {p.label}
          </Button>
        ))}
      </div>
    </div>
  );
}
