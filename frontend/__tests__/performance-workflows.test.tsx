import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { notificationHref } from "@/lib/notification-links";
import { requestScope, runsInBackground } from "@/app/(dashboard)/performance/_lib/ptm";
import { progressYMax } from "@/app/(dashboard)/performance/_lib/matrix";
import type { MatrixRow, PerfJobView, PtmRequestView } from "@/app/(dashboard)/performance/_schemas/performance";

const mutateAsync = vi.fn();
const download = vi.fn();
vi.mock("@/components/ui/toast", () => ({ useToast: () => ({ success: vi.fn(), error: vi.fn(), info: vi.fn() }) }));
vi.mock("@/app/(dashboard)/performance/_hooks/use-performance", () => ({
  usePtmRequestAction: () => ({ mutateAsync, isPending: false }),
  usePerfJob: () => ({ data: undefined }),
  downloadPerfJob: (...a: unknown[]) => download(...a),
}));

import { JobRow, RequestsTable } from "@/app/(dashboard)/performance/_components/ptm-workflow";

function request(p: Partial<PtmRequestView> = {}): PtmRequestView {
  return {
    id: "r1", state: "REQUESTED", batch_id: "b1", batch_name: "12th IMPULSE", student_ids: ["s1", "s2"],
    student_names: ["Diya", "Chirag"], whole_batch: false, period: { from: "2026-11-01", to: "2026-11-30" },
    reason: "PTM on Saturday", requested_by: "t1", requested_by_name: "Mr. Rao", requested_at: "2026-12-01T10:00:00Z",
    decided_by_name: null, decided_at: null, decision_note: null, report_ids: [], job_id: null, mine: false, ...p,
  };
}

function job(p: Partial<PerfJobView> = {}): PerfJobView {
  return {
    id: "j1", kind: "PTM_BATCH", state: "RUNNING", phase: "Generating reports (40/125)", total: 126, done: 40,
    percent: 32, batch_id: "b1", batch_name: "12th IMPULSE", students: 125, period: { from: "2026-11-01", to: "2026-11-30" },
    file_name: null, downloadable: false, error: null, result: null, created_at: "2026-12-04T10:00:00Z",
    started_at: "2026-12-04T10:00:01Z", finished_at: null, expires_at: null, ...p,
  };
}

beforeEach(() => {
  mutateAsync.mockReset().mockResolvedValue(request({ state: "APPROVED", report_ids: ["p1", "p2"] }));
  download.mockReset().mockResolvedValue(undefined);
});

describe("workflow helpers", () => {
  it("routes notifications to the right page", () => {
    expect(notificationHref({ record_type: "ptm_report", record_id: "abc" })).toBe("/performance/ptm/abc");
    expect(notificationHref({ record_type: "ptm_reports", record_id: "batch" })).toBe("/performance/ptm");
    expect(notificationHref({ record_type: "perf_job", record_id: "j" })).toBe("/performance/ptm");
    expect(notificationHref({ record_type: "matrix", record_id: "c1" })).toBe("/performance/matrix/c1");
    expect(notificationHref({ record_type: "weekend_plan", record_id: "x" })).toBeNull();
  });
  it("describes request scope and the background threshold", () => {
    expect(requestScope({ whole_batch: true, student_names: [] })).toBe("Whole batch");
    expect(requestScope({ whole_batch: false, student_names: ["Diya"] })).toBe("Diya");
    expect(requestScope({ whole_batch: false, student_names: ["Diya", "Esha"] })).toBe("2 students");
    expect(runsInBackground(29, 30)).toBe(false);
    expect(runsInBackground(125, 30)).toBe(true);
    expect(runsInBackground(30, undefined)).toBe(true);
  });
  it("picks a friendly y-axis for the progress chart", () => {
    const rows = (vals: number[]) => [{ progress: vals } as unknown as MatrixRow];
    expect(progressYMax({ mode: "B", rows: rows([79.6]) })).toBe(100);
    expect(progressYMax({ mode: "A", rows: rows([180, 796]) })).toBe(800);
    expect(progressYMax({ mode: "A", rows: rows([1720]) })).toBe(2000);
    expect(progressYMax({ mode: "A", rows: [] })).toBe(100);
  });
});

describe("RequestsTable", () => {
  it("lets an admin approve, and requires a note to decline", async () => {
    const user = userEvent.setup();
    render(<RequestsTable rows={[request()]} isAdmin branchId="br" />);
    expect(screen.getByText(/2 students · 12th IMPULSE/)).toBeInTheDocument();
    expect(screen.getByText(/PTM on Saturday/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Withdraw" })).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Approve & generate/ }));
    expect(mutateAsync).toHaveBeenCalledWith({ id: "r1", action: "approve", note: undefined });

    await user.click(screen.getByRole("button", { name: /Decline/ }));
    const confirm = await screen.findByRole("button", { name: "Decline" });
    expect(confirm).toBeDisabled();
    await user.type(screen.getByLabelText("Note to the teacher"), "Next month");
    await user.click(confirm);
    expect(mutateAsync).toHaveBeenLastCalledWith({ id: "r1", action: "reject", note: "Next month" });
  });

  it("shows a teacher only Withdraw on their pending request, and outcomes after a decision", async () => {
    const user = userEvent.setup();
    const { rerender } = render(<RequestsTable rows={[request({ mine: true })]} isAdmin={false} branchId="br" />);
    expect(screen.queryByRole("button", { name: /Approve/ })).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Withdraw" }));
    expect(mutateAsync).toHaveBeenCalledWith({ id: "r1", action: "cancel", note: undefined });

    rerender(
      <RequestsTable
        rows={[request({ mine: true, state: "REJECTED", decided_by_name: "Admin", decision_note: "Batch PTM next month" })]}
        isAdmin={false}
        branchId="br"
      />,
    );
    expect(screen.getByText("Declined")).toBeInTheDocument();
    expect(screen.getByText("Admin: Batch PTM next month")).toBeInTheDocument();
    rerender(<RequestsTable rows={[request({ state: "APPROVED", report_ids: ["p1"] })]} isAdmin={false} branchId="br" />);
    expect(screen.getByRole("link", { name: "Open the report" })).toHaveAttribute("href", "/performance/ptm/p1");
  });

  it("has a friendly empty state", () => {
    render(<RequestsTable rows={[]} isAdmin={false} branchId="br" />);
    expect(screen.getByText("You haven't requested any reports.")).toBeInTheDocument();
  });
});

describe("JobRow", () => {
  it("shows progress while running, a download when ready, and the error when failed", async () => {
    const user = userEvent.setup();
    const { rerender } = render(<JobRow job={job()} branchId="br" />);
    expect(screen.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "32");
    expect(screen.getByText(/Generating reports \(40\/125\)/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Download/ })).not.toBeInTheDocument();

    const ready = job({ state: "DONE", percent: 100, downloadable: true, file_name: "PTM_12th_PTM.pdf", phase: "Ready", expires_at: "2026-12-11T10:00:00Z" });
    rerender(<JobRow job={ready} branchId="br" />);
    expect(screen.queryByRole("progressbar")).not.toBeInTheDocument();
    expect(screen.getByText(/available until/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Download PDF/ }));
    expect(download).toHaveBeenCalledWith("br", ready);

    rerender(<JobRow job={job({ state: "FAILED", error: "This batch is not assigned to you", percent: 32 })} branchId="br" />);
    expect(screen.getByText("Failed")).toBeInTheDocument();
    expect(screen.getByText("This batch is not assigned to you")).toBeInTheDocument();
  });
});
