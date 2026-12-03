"use client";

// Small dependency-free SVG chart kit for the Performance suite.
// Series are told apart by dash pattern + marker shape as well as colour, so
// charts stay readable on a black-and-white A4 print. Absent (AB) points are
// gaps in the line with an "AB" marker — never a drop to zero.

import { useId } from "react";

const PALETTE = ["#2563eb", "#dc2626", "#16a34a", "#d97706", "#7c3aed", "#0891b2", "#be185d"];
const DASHES = ["", "6 4", "2 3", "10 3 2 3", "4 4", "1 4", "8 2"];
const SUBJECT_COLORS: Record<string, string> = {
  Physics: "#2563eb",
  Chemistry: "#16a34a",
  Maths: "#d97706",
  Mathematics: "#d97706",
  Biology: "#7c3aed",
};

export function seriesColor(i: number, name?: string): string {
  return (name && SUBJECT_COLORS[name]) || PALETTE[i % PALETTE.length];
}

type Marker = "circle" | "square" | "triangle" | "diamond";
const MARKERS: Marker[] = ["circle", "square", "triangle", "diamond"];

function MarkerShape({ x, y, kind, color }: { x: number; y: number; kind: Marker; color: string }) {
  const s = 3.5;
  if (kind === "square") return <rect x={x - s} y={y - s} width={s * 2} height={s * 2} fill={color} />;
  if (kind === "triangle")
    return <polygon points={`${x},${y - s - 1} ${x - s - 1},${y + s} ${x + s + 1},${y + s}`} fill={color} />;
  if (kind === "diamond")
    return <polygon points={`${x},${y - s - 1} ${x + s + 1},${y} ${x},${y + s + 1} ${x - s - 1},${y}`} fill={color} />;
  return <circle cx={x} cy={y} r={s} fill={color} />;
}

export interface LineSeries {
  name: string;
  values: (number | null)[];
  color?: string;
}

const W = 640;
const PAD = { l: 34, r: 12, t: 12, b: 34 };

function yTicks(max: number): number[] {
  return [0, max * 0.25, max * 0.5, max * 0.75, max];
}

function shortLabel(s: string, n = 12): string {
  return s.length > n ? `${s.slice(0, n - 1)}…` : s;
}

export function LineChart({
  labels,
  series,
  height = 220,
  yMax = 100,
  showAb = true,
  ariaLabel,
}: {
  labels: string[];
  series: LineSeries[];
  height?: number;
  yMax?: number;
  showAb?: boolean;
  ariaLabel: string;
}) {
  const n = labels.length;
  if (n === 0 || series.every((s) => s.values.every((v) => v === null))) {
    return <ChartEmpty height={height} />;
  }
  const iw = W - PAD.l - PAD.r;
  const ih = height - PAD.t - PAD.b;
  const x = (i: number) => PAD.l + (n === 1 ? iw / 2 : (i / (n - 1)) * iw);
  const y = (v: number) => PAD.t + ih - (Math.max(0, Math.min(v, yMax)) / yMax) * ih;

  return (
    <div className="w-full">
      <svg viewBox={`0 0 ${W} ${height}`} className="h-auto w-full" role="img" aria-label={ariaLabel}>
        {yTicks(yMax).map((t) => (
          <g key={t}>
            <line x1={PAD.l} x2={W - PAD.r} y1={y(t)} y2={y(t)} stroke="currentColor" strokeOpacity={0.1} />
            <text x={PAD.l - 6} y={y(t) + 3} textAnchor="end" fontSize={10} fill="currentColor" opacity={0.6}>
              {Math.round(t)}
            </text>
          </g>
        ))}
        {labels.map((l, i) => (
          <text
            key={`${l}-${i}`}
            x={x(i)}
            y={height - 10}
            textAnchor="middle"
            fontSize={9.5}
            fill="currentColor"
            opacity={0.65}
          >
            {n > 10 && i % 2 === 1 ? "" : shortLabel(l)}
          </text>
        ))}
        {series.map((s, si) => {
          const color = s.color ?? seriesColor(si, s.name);
          // Split into contiguous runs so AB leaves a gap (broken line).
          const runs: { i: number; v: number }[][] = [];
          let cur: { i: number; v: number }[] = [];
          s.values.forEach((v, i) => {
            if (v === null) {
              if (cur.length) runs.push(cur);
              cur = [];
            } else cur.push({ i, v });
          });
          if (cur.length) runs.push(cur);
          return (
            <g key={s.name}>
              {runs.map((run, ri) =>
                run.length > 1 ? (
                  <polyline
                    key={ri}
                    fill="none"
                    stroke={color}
                    strokeWidth={2}
                    strokeDasharray={DASHES[si % DASHES.length]}
                    points={run.map((p) => `${x(p.i)},${y(p.v)}`).join(" ")}
                  />
                ) : null,
              )}
              {s.values.map((v, i) =>
                v === null ? null : (
                  <g key={i}>
                    <MarkerShape x={x(i)} y={y(v)} kind={MARKERS[si % MARKERS.length]} color={color} />
                    <title>{`${s.name} · ${labels[i]}: ${v.toFixed(1)}%`}</title>
                  </g>
                ),
              )}
              {showAb && si === 0
                ? s.values.map((v, i) =>
                    v === null ? (
                      <g key={`ab-${i}`}>
                        <text x={x(i)} y={y(0) - 4} textAnchor="middle" fontSize={10} fontStyle="italic" fill="#6b7280">
                          AB
                        </text>
                        <title>{`${labels[i]}: AB (absent)`}</title>
                      </g>
                    ) : null,
                  )
                : null}
            </g>
          );
        })}
      </svg>
      {series.length > 1 && <Legend items={series.map((s, i) => ({ name: s.name, color: s.color ?? seriesColor(i, s.name), dash: DASHES[i % DASHES.length] }))} />}
    </div>
  );
}

export interface BarGroup {
  name: string;
  values: (number | null)[];
  color?: string;
}

export function BarChart({
  categories,
  groups,
  height = 220,
  yMax,
  ariaLabel,
  valueSuffix = "%",
}: {
  categories: string[];
  groups: BarGroup[];
  height?: number;
  yMax?: number;
  ariaLabel: string;
  valueSuffix?: string;
}) {
  const uid = useId().replace(/:/g, "");
  const all = groups.flatMap((g) => g.values).filter((v): v is number => v !== null);
  if (!categories.length || !all.length) return <ChartEmpty height={height} />;
  const max = yMax ?? Math.max(1, Math.ceil(Math.max(...all) / 5) * 5);
  const iw = W - PAD.l - PAD.r;
  const ih = height - PAD.t - PAD.b;
  const slot = iw / categories.length;
  const bw = Math.min(28, (slot * 0.75) / groups.length);
  const y = (v: number) => PAD.t + ih - (Math.min(v, max) / max) * ih;
  return (
    <div className="w-full">
      <svg viewBox={`0 0 ${W} ${height}`} className="h-auto w-full" role="img" aria-label={ariaLabel}>
        <defs>
          {groups.map((g, gi) => (
            <pattern key={gi} id={`${uid}-p${gi}`} width={6} height={6} patternUnits="userSpaceOnUse" patternTransform={`rotate(${gi * 45})`}>
              <rect width={6} height={6} fill={g.color ?? seriesColor(gi, g.name)} />
              {gi > 0 && <line x1={0} y1={0} x2={0} y2={6} stroke="white" strokeWidth={gi % 2 ? 1.5 : 3} strokeOpacity={0.55} />}
            </pattern>
          ))}
        </defs>
        {yTicks(max).map((t) => (
          <g key={t}>
            <line x1={PAD.l} x2={W - PAD.r} y1={y(t)} y2={y(t)} stroke="currentColor" strokeOpacity={0.1} />
            <text x={PAD.l - 6} y={y(t) + 3} textAnchor="end" fontSize={10} fill="currentColor" opacity={0.6}>
              {Math.round(t)}
            </text>
          </g>
        ))}
        {categories.map((c, ci) => {
          const x0 = PAD.l + ci * slot + (slot - bw * groups.length) / 2;
          return (
            <g key={`${c}-${ci}`}>
              {groups.map((g, gi) => {
                const v = g.values[ci];
                if (v === null || v === undefined) return null;
                return (
                  <g key={gi}>
                    <rect x={x0 + gi * bw} y={y(v)} width={bw - 2} height={Math.max(0, y(0) - y(v))} fill={`url(#${uid}-p${gi})`} rx={2} />
                    <title>{`${g.name} · ${c}: ${Number.isInteger(v) ? v : v.toFixed(1)}${valueSuffix}`}</title>
                  </g>
                );
              })}
              <text x={PAD.l + ci * slot + slot / 2} y={height - 10} textAnchor="middle" fontSize={9.5} fill="currentColor" opacity={0.65}>
                {shortLabel(c, categories.length > 8 ? 8 : 14)}
              </text>
            </g>
          );
        })}
      </svg>
      {groups.length > 1 && <Legend items={groups.map((g, i) => ({ name: g.name, color: g.color ?? seriesColor(i, g.name) }))} />}
    </div>
  );
}

/** Bars = attendance (0–100) per point, line = marks % — PRD "attendance vs marks". */
export function ComboChart({
  labels,
  bars,
  line,
  barName,
  lineName,
  height = 220,
  ariaLabel,
}: {
  labels: string[];
  bars: (number | null)[];
  line: (number | null)[];
  barName: string;
  lineName: string;
  height?: number;
  ariaLabel: string;
}) {
  const n = labels.length;
  if (!n) return <ChartEmpty height={height} />;
  const iw = W - PAD.l - PAD.r;
  const ih = height - PAD.t - PAD.b;
  const slot = iw / n;
  const bw = Math.min(26, slot * 0.55);
  const cx = (i: number) => PAD.l + i * slot + slot / 2;
  const y = (v: number) => PAD.t + ih - (Math.max(0, Math.min(v, 100)) / 100) * ih;
  const runs: { i: number; v: number }[][] = [];
  let cur: { i: number; v: number }[] = [];
  line.forEach((v, i) => {
    if (v === null) {
      if (cur.length) runs.push(cur);
      cur = [];
    } else cur.push({ i, v });
  });
  if (cur.length) runs.push(cur);
  return (
    <div className="w-full">
      <svg viewBox={`0 0 ${W} ${height}`} className="h-auto w-full" role="img" aria-label={ariaLabel}>
        {yTicks(100).map((t) => (
          <g key={t}>
            <line x1={PAD.l} x2={W - PAD.r} y1={y(t)} y2={y(t)} stroke="currentColor" strokeOpacity={0.1} />
            <text x={PAD.l - 6} y={y(t) + 3} textAnchor="end" fontSize={10} fill="currentColor" opacity={0.6}>
              {t}
            </text>
          </g>
        ))}
        {bars.map((v, i) =>
          v === null ? null : (
            <g key={`b${i}`}>
              <rect x={cx(i) - bw / 2} y={y(v)} width={bw} height={Math.max(0, y(0) - y(v))} fill="#94a3b8" fillOpacity={0.45} stroke="#64748b" strokeWidth={0.8} rx={2} />
              <title>{`${barName} · ${labels[i]}: ${v.toFixed(0)}%`}</title>
            </g>
          ),
        )}
        {runs.map((run, ri) =>
          run.length > 1 ? (
            <polyline key={ri} fill="none" stroke="#2563eb" strokeWidth={2.2} points={run.map((p) => `${cx(p.i)},${y(p.v)}`).join(" ")} />
          ) : null,
        )}
        {line.map((v, i) =>
          v === null ? (
            <text key={`ab${i}`} x={cx(i)} y={y(0) - 4} textAnchor="middle" fontSize={10} fontStyle="italic" fill="#6b7280">
              AB
            </text>
          ) : (
            <g key={`l${i}`}>
              <circle cx={cx(i)} cy={y(v)} r={3.5} fill="#2563eb" />
              <title>{`${lineName} · ${labels[i]}: ${v.toFixed(1)}%`}</title>
            </g>
          ),
        )}
        {labels.map((l, i) => (
          <text key={`x${i}`} x={cx(i)} y={height - 10} textAnchor="middle" fontSize={9.5} fill="currentColor" opacity={0.65}>
            {n > 10 && i % 2 === 1 ? "" : shortLabel(l)}
          </text>
        ))}
      </svg>
      <Legend
        items={[
          { name: barName, color: "#94a3b8", box: true },
          { name: lineName, color: "#2563eb" },
        ]}
      />
    </div>
  );
}

function Legend({ items }: { items: { name: string; color: string; dash?: string; box?: boolean }[] }) {
  return (
    <div className="mt-1 flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
      {items.map((it) => (
        <span key={it.name} className="inline-flex items-center gap-1.5">
          <svg width={22} height={10} aria-hidden>
            {it.box ? (
              <rect x={4} y={1} width={14} height={8} fill={it.color} fillOpacity={0.5} stroke={it.color} />
            ) : (
              <line x1={1} y1={5} x2={21} y2={5} stroke={it.color} strokeWidth={2} strokeDasharray={it.dash} />
            )}
          </svg>
          {it.name}
        </span>
      ))}
    </div>
  );
}

function ChartEmpty({ height }: { height: number }) {
  return (
    <div className="flex items-center justify-center rounded-md border border-dashed text-sm text-muted-foreground" style={{ height: height * 0.6 }}>
      No data
    </div>
  );
}
