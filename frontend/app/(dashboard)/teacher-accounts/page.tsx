"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { PageHeader } from "@/components/layout/page-header";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Card, CardContent } from "@/components/ui/card";
import { useToast } from "@/components/ui/toast";
import apiClient, { apiErrorMessage } from "@/services/api-client";
import { useBranchId } from "@/store/user-store";
import { useRowSelection } from "@/hooks/use-row-selection";
import {
  STATUS_FILTERS,
  STATUS_LABEL,
  filterAccounts,
  type StaffAccountRow,
} from "./_components/accounts";

// Staff portal accounts for EVERY department (teachers, office, housekeeping,
// security, …). The route keeps its old /teacher-accounts path.

interface Created {
  employee_code: string;
  name: string;
  temporary_password: string;
}

export default function StaffAccountsPage() {
  const { branchId } = useBranchId();
  const toast = useToast();
  const sel = useRowSelection();
  const [rows, setRows] = useState<StaffAccountRow[]>([]);
  const [search, setSearch] = useState("");
  const [dept, setDept] = useState("all");
  const [status, setStatus] = useState("all");
  const [busy, setBusy] = useState(false);
  const [created, setCreated] = useState<Created[] | null>(null);

  const load = useCallback(async () => {
    if (!branchId) return;
    const r = await apiClient.get<StaffAccountRow[]>("/api/v1/admin/teacher-accounts", {
      params: { branch_id: branchId },
    });
    setRows(r.data);
  }, [branchId]);

  useEffect(() => {
    // load() sets state only after an await (not synchronously).
    // eslint-disable-next-line react-hooks/set-state-in-effect
    load();
  }, [load]);

  const departments = useMemo(
    () => [...new Set(rows.map((r) => r.department ?? "—"))].sort(),
    [rows],
  );
  const filtered = useMemo(
    () => filterAccounts(rows, dept, status, search),
    [rows, dept, status, search],
  );
  // Only staff without an account can be selected for creation.
  const selectable = filtered.filter((r) => !r.has_account).map((r) => r.staff_id);
  const allOn = selectable.length > 0 && selectable.every((id) => sel.isSelected(id));
  const withAccount = rows.filter((r) => r.has_account).length;

  async function act(path: string, ok: string) {
    setBusy(true);
    try {
      await apiClient.post(`/api/v1/admin/teacher-accounts/${path}`, null, {
        params: { branch_id: branchId },
      });
      toast.success(ok);
      await load();
    } catch (e) {
      toast.error("Action failed", apiErrorMessage(e, "Try again."));
    } finally {
      setBusy(false);
    }
  }

  async function createSelected() {
    if (!branchId || sel.count === 0) return;
    setBusy(true);
    try {
      const r = await apiClient.post(
        "/api/v1/admin/teacher-accounts/bulk-create",
        { staff_ids: sel.selected },
        { params: { branch_id: branchId } },
      );
      setCreated(r.data.created);
      sel.clear();
      toast.success(`${r.data.count} account(s) created`);
      await load();
    } catch (e) {
      toast.error("Create failed", apiErrorMessage(e, "Try again."));
    } finally {
      setBusy(false);
    }
  }

  async function reset(staffId: string) {
    setBusy(true);
    try {
      const r = await apiClient.post(
        `/api/v1/admin/teacher-accounts/${staffId}/reset-password`,
        null,
        { params: { branch_id: branchId } },
      );
      setCreated([r.data]);
      toast.success("Password reset — new temporary password issued");
      await load();
    } catch (e) {
      toast.error("Reset failed", apiErrorMessage(e, "Try again."));
    } finally {
      setBusy(false);
    }
  }

  function downloadCsv() {
    if (!created) return;
    const lines = ["Employee Code,Name,Temporary Password"].concat(
      created.map((c) => `${c.employee_code},"${c.name}",${c.temporary_password}`),
    );
    const blob = new Blob([lines.join("\n")], { type: "text/csv" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "staff-temporary-passwords.csv";
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  }

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="Staff Accounts"
        description="Portal logins for every department — teachers, office, housekeeping, security. Tick staff without an account and create; reset, unlock or disable existing ones."
      />

      {/* One-time temporary passwords (shown once). */}
      {created && created.length > 0 && (
        <Card>
          <CardContent className="flex flex-col gap-3 pt-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="text-sm font-semibold">
                Temporary passwords — shown once. Hand them out now.
              </p>
              <Button size="sm" variant="secondary" onClick={downloadCsv}>
                Download CSV
              </Button>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="text-left text-muted-foreground">
                    <th className="py-1 pr-4">Code</th>
                    <th className="py-1 pr-4">Name</th>
                    <th className="py-1">Temporary password</th>
                  </tr>
                </thead>
                <tbody>
                  {created.map((c) => (
                    <tr key={c.employee_code} className="border-t">
                      <td className="py-1 pr-4 tabular-nums">{c.employee_code}</td>
                      <td className="py-1 pr-4">{c.name}</td>
                      <td className="py-1 font-mono">{c.temporary_password}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <Button size="sm" variant="ghost" onClick={() => setCreated(null)}>
              Dismiss
            </Button>
          </CardContent>
        </Card>
      )}

      <div className="flex flex-wrap items-center gap-2">
        <Input
          placeholder="Search by code or name…"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          className="w-full sm:max-w-xs"
        />
        <select
          aria-label="Department"
          value={dept}
          onChange={(e) => setDept(e.target.value)}
          className="h-9 rounded-md border border-input bg-background px-2 text-sm"
        >
          <option value="all">All departments</option>
          {departments.map((d) => (
            <option key={d} value={d}>
              {d}
            </option>
          ))}
        </select>
        <select
          aria-label="Account status"
          value={status}
          onChange={(e) => setStatus(e.target.value)}
          className="h-9 rounded-md border border-input bg-background px-2 text-sm"
        >
          {STATUS_FILTERS.map((s) => (
            <option key={s} value={s}>
              {s === "all" ? "Any status" : STATUS_LABEL[s]}
            </option>
          ))}
        </select>
        <span className="text-xs text-muted-foreground">
          {withAccount} of {rows.length} staff have an account
        </span>
      </div>

      {sel.count > 0 && (
        <div className="flex flex-wrap items-center gap-2 rounded-lg border border-primary/30 bg-primary/5 px-3 py-2">
          <span className="text-sm font-medium">{sel.count} selected</span>
          <Button size="sm" onClick={createSelected} disabled={busy}>
            Create {sel.count} account{sel.count === 1 ? "" : "s"}
          </Button>
          <Button variant="ghost" size="sm" onClick={sel.clear} disabled={busy}>
            Clear
          </Button>
        </div>
      )}

      <div className="overflow-x-auto rounded-lg border">
        <table className="w-full text-sm">
          <thead className="bg-muted/30 text-left">
            <tr>
              <th className="w-8 px-3 py-2">
                <input
                  type="checkbox"
                  aria-label="Select all without an account"
                  checked={allOn}
                  disabled={selectable.length === 0}
                  onChange={() => sel.toggleAll(selectable)}
                />
              </th>
              <th className="px-3 py-2">Code</th>
              <th className="px-3 py-2">Name</th>
              <th className="px-3 py-2">Department</th>
              <th className="px-3 py-2">Status</th>
              <th className="px-3 py-2">Last login</th>
              <th className="px-3 py-2 text-right">Actions</th>
            </tr>
          </thead>
          <tbody>
            {filtered.length === 0 ? (
              <tr>
                <td colSpan={7} className="px-3 py-6 text-center text-muted-foreground">
                  No staff match these filters.
                </td>
              </tr>
            ) : (
              filtered.map((a) => (
                <tr key={a.staff_id} className="border-t">
                  <td className="px-3 py-2">
                    {!a.has_account && (
                      <input
                        type="checkbox"
                        aria-label={`Select ${a.name}`}
                        checked={sel.isSelected(a.staff_id)}
                        onChange={() => sel.toggle(a.staff_id)}
                      />
                    )}
                  </td>
                  <td className="px-3 py-2 tabular-nums">{a.employee_code}</td>
                  <td className="px-3 py-2">{a.name}</td>
                  <td className="px-3 py-2 text-muted-foreground">{a.department ?? "—"}</td>
                  <td className="px-3 py-2">{STATUS_LABEL[a.status] ?? a.status}</td>
                  <td className="px-3 py-2 text-muted-foreground">
                    {a.last_login_at ? new Date(a.last_login_at).toLocaleString() : "—"}
                  </td>
                  <td className="px-3 py-2">
                    {a.has_account && (
                      <div className="flex flex-wrap justify-end gap-1">
                        <Button
                          size="sm"
                          variant="secondary"
                          disabled={busy}
                          onClick={() => reset(a.staff_id)}
                        >
                          Reset
                        </Button>
                        {a.status === "locked" && (
                          <Button
                            size="sm"
                            variant="secondary"
                            disabled={busy}
                            onClick={() => act(`${a.staff_id}/unlock`, "Unlocked")}
                          >
                            Unlock
                          </Button>
                        )}
                        {a.status === "disabled" ? (
                          <Button
                            size="sm"
                            variant="secondary"
                            disabled={busy}
                            onClick={() => act(`${a.staff_id}/enable`, "Enabled")}
                          >
                            Enable
                          </Button>
                        ) : (
                          <Button
                            size="sm"
                            variant="secondary"
                            disabled={busy}
                            onClick={() => act(`${a.staff_id}/disable`, "Disabled")}
                          >
                            Disable
                          </Button>
                        )}
                      </div>
                    )}
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
