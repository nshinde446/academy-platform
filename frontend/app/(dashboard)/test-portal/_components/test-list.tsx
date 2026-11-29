"use client";

import { useMemo, useState } from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { SelectionBar } from "@/components/ui/selection-bar";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import type { RowSelection } from "@/hooks/use-row-selection";
import {
  testStatus,
  type PortalTestSummary,
  type TestStatus,
  type TestSummary,
} from "../_schemas/test-portal";

const STATUS_META: Record<TestStatus, { label: string; variant: "secondary" | "warning" | "success" }> = {
  awaiting: { label: "Awaiting results", variant: "secondary" },
  review: { label: "Needs review", variant: "warning" },
  ready: { label: "Results ready", variant: "success" },
};

const FILTERS: { value: TestStatus | "all"; label: string }[] = [
  { value: "all", label: "All" },
  { value: "awaiting", label: "Awaiting" },
  { value: "review", label: "Review" },
  { value: "ready", label: "Ready" },
];

export function fmtDate(iso: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  return Number.isNaN(d.getTime())
    ? "—"
    : d.toLocaleDateString(undefined, { day: "2-digit", month: "short", year: "numeric" });
}

interface Props {
  tests: TestSummary[];
  summary: Record<string, PortalTestSummary> | undefined;
  selectedId: string | null;
  onSelect: (id: string) => void;
  // Edit / delete are admin-only; marks-entry staff get a plain list.
  canManage: boolean;
  selection: RowSelection;
  deleting: boolean;
  onEdit: (test: TestSummary) => void;
  onDelete: (ids: string[]) => void;
}

export function TestList({
  tests,
  summary,
  selectedId,
  onSelect,
  canManage,
  selection,
  deleting,
  onEdit,
  onDelete,
}: Props) {
  const [q, setQ] = useState("");
  const [filter, setFilter] = useState<TestStatus | "all">("all");

  // Newest first — the test you just ran is the one you're looking for.
  const visible = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return [...tests]
      .sort((a, b) => (b.scheduled_at ?? "").localeCompare(a.scheduled_at ?? ""))
      .filter((t) => !needle || t.name.toLowerCase().includes(needle))
      .filter((t) => filter === "all" || testStatus(summary?.[t.id]) === filter);
  }, [tests, q, filter, summary]);

  const visibleIds = visible.map((t) => t.id);
  const allOn = visibleIds.length > 0 && visibleIds.every((id) => selection.isSelected(id));

  return (
    <div className="flex flex-col gap-2">
      <Input
        type="search"
        placeholder="Search tests…"
        value={q}
        onChange={(e) => setQ(e.target.value)}
        aria-label="Search tests"
      />
      <div className="flex flex-wrap items-center gap-1" role="group" aria-label="Filter by status">
        {FILTERS.map((f) => (
          <Button
            key={f.value}
            size="xs"
            variant={filter === f.value ? "default" : "ghost"}
            aria-pressed={filter === f.value}
            onClick={() => setFilter(f.value)}
          >
            {f.label}
          </Button>
        ))}
        {canManage && visible.length > 0 && (
          <label className="ml-auto flex cursor-pointer items-center gap-1.5 text-xs text-muted-foreground">
            <input
              type="checkbox"
              className="size-3.5 accent-primary"
              checked={allOn}
              onChange={() => selection.toggleAll(visibleIds)}
              aria-label="Select all visible tests"
            />
            Select all
          </label>
        )}
      </div>

      {canManage && (
        <SelectionBar
          count={selection.count}
          noun="test"
          pending={deleting}
          onDelete={() => onDelete(selection.selected)}
          onClear={selection.clear}
        />
      )}

      {visible.length === 0 ? (
        <Card size="sm">
          <CardContent>
            <p className="text-sm text-muted-foreground">
              {tests.length === 0
                ? "No tests yet. Schedule one to get started."
                : "No tests match this search or filter."}
            </p>
          </CardContent>
        </Card>
      ) : (
        <ul className="flex max-h-[70vh] flex-col gap-1.5 overflow-y-auto pr-0.5">
          {visible.map((t) => {
            const s = summary?.[t.id];
            const meta = STATUS_META[testStatus(s)];
            const active = t.id === selectedId;
            return (
              <li
                key={t.id}
                className={`group flex items-start gap-2 rounded-lg border px-2.5 py-2 transition-colors ${
                  active ? "border-primary bg-primary/5" : "border-border hover:bg-muted"
                }`}
              >
                {canManage && (
                  <input
                    type="checkbox"
                    className="mt-1 size-3.5 shrink-0 accent-primary"
                    checked={selection.isSelected(t.id)}
                    onChange={() => selection.toggle(t.id)}
                    aria-label={`Select ${t.name}`}
                  />
                )}
                <button
                  type="button"
                  onClick={() => onSelect(t.id)}
                  className="flex min-w-0 flex-1 flex-col items-start gap-1 text-left"
                  aria-current={active ? "true" : undefined}
                >
                  <span className="w-full truncate text-sm font-medium" title={t.name}>
                    {t.name}
                  </span>
                  <span className="flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground">
                    {fmtDate(t.scheduled_at)} · {t.total_marks} marks
                    {t.omr_type && <Badge variant="secondary">{t.omr_type}</Badge>}
                  </span>
                  <span className="flex flex-wrap items-center gap-1.5 text-xs">
                    <Badge variant={meta.variant}>{meta.label}</Badge>
                    {s && s.appeared + s.absent > 0 && (
                      <span className="text-muted-foreground tabular-nums">
                        {s.appeared} appeared · {s.absent} absent
                      </span>
                    )}
                  </span>
                </button>
                {canManage && (
                  <DropdownMenu>
                    <DropdownMenuTrigger
                      render={
                        <Button
                          size="icon-xs"
                          variant="ghost"
                          aria-label={`Actions for ${t.name}`}
                          className="shrink-0"
                        >
                          ⋯
                        </Button>
                      }
                    />
                    <DropdownMenuContent>
                      <DropdownMenuItem onClick={() => onEdit(t)}>Edit details</DropdownMenuItem>
                      <DropdownMenuSeparator />
                      <DropdownMenuItem destructive onClick={() => onDelete([t.id])}>
                        Delete test
                      </DropdownMenuItem>
                    </DropdownMenuContent>
                  </DropdownMenu>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
