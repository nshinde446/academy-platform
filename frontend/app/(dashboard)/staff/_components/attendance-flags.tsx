import { Badge } from "@/components/ui/badge";

/** Day flags from the staff attendance policy engine (backend
 * staff_policy_service.ALL_FLAGS). */
export type AttendanceFlag =
  | "LATE"
  | "LECTURE_MISSED"
  | "SHORT_HOURS"
  | "INCOMPLETE"
  | "COMP_OFF"
  | "MANUAL_PUNCH"
  | "NO_SHIFT"
  | "LECTURE_SET";

export const FLAG_META: Record<
  AttendanceFlag,
  {
    label: string;
    hint: string;
    variant: "destructive" | "warning" | "secondary" | "success" | "outline";
  }
> = {
  LATE: {
    label: "Late",
    hint: "Arrived after the reference time (first lecture for teachers, shift start for non-teaching). Fine applied.",
    variant: "destructive",
  },
  LECTURE_MISSED: {
    label: "Lecture missed",
    hint: "Punched in but did not take the first lecture (no-show or a substitute took it). Flag only, no fine.",
    variant: "warning",
  },
  SHORT_HOURS: {
    label: "Short hours",
    hint: "Worked less than the minimum hours for the shift. Mention only, no fine or deduction.",
    variant: "warning",
  },
  INCOMPLETE: {
    label: "Incomplete",
    hint: "IN punch without an OUT punch. Fix it with a manual punch.",
    variant: "warning",
  },
  COMP_OFF: {
    label: "Comp-off",
    hint: "Worked on a weekly off or holiday. No fine; the day is banked in payroll.",
    variant: "success",
  },
  MANUAL_PUNCH: {
    label: "Manual",
    hint: "Punch added by an admin, with a reason.",
    variant: "secondary",
  },
  LECTURE_SET: {
    label: "1st lecture set",
    hint: "The teacher set their own First Lecture Time for this day; lateness is judged against it.",
    variant: "secondary",
  },
  NO_SHIFT: {
    label: "No shift",
    hint: "No shift is set for this working day, so lateness couldn't be judged. Set it under Staff → Shifts.",
    variant: "outline",
  },
};

export function isFlag(f: string): f is AttendanceFlag {
  return f in FLAG_META;
}

export function FlagBadges({
  flags,
  hide = [],
}: {
  flags: string[];
  hide?: AttendanceFlag[];
}) {
  const shown = flags.filter(isFlag).filter((f) => !hide.includes(f));
  if (shown.length === 0) return null;
  return (
    <span className="inline-flex flex-wrap gap-1">
      {shown.map((f) => (
        <Badge
          key={f}
          variant={FLAG_META[f].variant}
          className="text-[10px]"
          title={FLAG_META[f].hint}
        >
          {FLAG_META[f].label}
        </Badge>
      ))}
    </span>
  );
}

export function formatRupees(n: number): string {
  return `₹${Math.round(n).toLocaleString("en-IN")}`;
}

export function staffTypeLabel(t: string | null | undefined): string {
  return t === "TEACHING" ? "Teaching" : "Non-teaching";
}
