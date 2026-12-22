import { Card, CardContent } from "@/components/ui/card";

/** GET /me/wof — the staff member's leave carry-forward (DOC-20261221 §1). */
export interface LeaveBalance {
  opening: number | null;
  opening_as_of: string | null;
  year: number;
  month: number;
  set_up: boolean;
  required_days: number;
  carry_forward: number;
  current_month: number;
  worked_off_days: number;
  total_available: number;
  taken: number;
  remaining: number;
}

const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August",
  "September", "October", "November", "December"];

/** The §1.4 Leave Summary rows. Holidays worked appear only when there are any. */
export function leaveSummaryRows(b: LeaveBalance): { label: string; value: number; strong?: boolean }[] {
  return [
    { label: "Carry-Forward Leave", value: b.carry_forward },
    { label: "Current Month Leave", value: b.current_month },
    ...(b.worked_off_days ? [{ label: "Holidays worked (+)", value: b.worked_off_days }] : []),
    { label: "Total Available Leave", value: b.total_available, strong: true },
    { label: "Leave Taken", value: b.taken },
    { label: "Remaining Balance", value: b.remaining, strong: true },
  ];
}

export function LeaveSummary({ balance }: { balance: LeaveBalance | null }) {
  return (
    <Card className="border-l-4 border-l-primary">
      <CardContent className="flex flex-col gap-3 pt-4">
        <div>
          <div className="text-sm font-semibold">
            Leave Summary{balance ? ` · ${MONTHS[balance.month - 1]} ${balance.year}` : ""}
          </div>
          <p className="text-xs text-muted-foreground">
            Unused leave carries forward to next month. Current Month Leave = days in the month −
            required working days{balance ? ` (${balance.required_days})` : ""}. Leave taken so far
            counts up to yesterday.
          </p>
        </div>
        {balance ? (
          <table className="w-full max-w-sm text-sm">
            <tbody>
              {leaveSummaryRows(balance).map((r) => (
                <tr key={r.label} className="border-b last:border-0">
                  <td className={`py-1.5 ${r.strong ? "font-semibold" : ""}`}>{r.label}</td>
                  <td
                    className={`py-1.5 text-right tabular-nums ${r.strong ? "font-bold" : ""} ${
                      r.value < 0 ? "text-destructive" : ""
                    }`}
                  >
                    {r.value}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <p className="text-sm text-muted-foreground">
            Not available yet — the office has not set your opening balance or this month’s working days.
          </p>
        )}
        {balance && !balance.set_up && (
          <p className="text-xs text-muted-foreground">
            This month is not set up in payroll yet, so the standard {balance.required_days} required days are used.
          </p>
        )}
      </CardContent>
    </Card>
  );
}
