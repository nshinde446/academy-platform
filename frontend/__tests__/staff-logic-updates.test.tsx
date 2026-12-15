import { describe, it, expect } from "vitest";
import { render, screen } from "@testing-library/react";
import { itemStars, starRule, starTotals, fmtStars, type StarCategory } from "@/lib/star-system";
import { validateFirstLecture } from "@/lib/first-lecture";
import { notificationHref } from "@/lib/notification-links";
import { noticeWhen, type UpcomingLateArrival } from "@/components/dashboard/upcoming-absences";
import { BatchPill, tieBreakText } from "@/app/(dashboard)/test-portal/_components/rank-list";

// Feature Spec DOC-20261212: automatic stars (§6), teacher First Lecture Time
// (§5), early leave on the dashboard (§4), rank-list batches + tie-break (§7).

describe("automatic star award", () => {
  it("scores an item like the server", () => {
    expect(itemStars(1, "3")).toBe(3);
    expect(itemStars(2, "8+")).toBe(16);
    expect(itemStars(5, "Yes")).toBe(5);
    expect(itemStars(5, "No")).toBe(0);
    expect(itemStars(1, "Partially Done")).toBe(0.5);
    expect(itemStars(-2, "1")).toBe(-2);
    expect(itemStars(undefined, "3")).toBe(0);
    expect(itemStars(1, "")).toBe(0);
  });

  it("totals earned and deductions", () => {
    const cats: StarCategory[] = [
      {
        id: "c1", name: "Classroom Work", is_deduction: false,
        items: [
          { id: "lec", name: "Regular lecture", input_type: "COUNT", options: ["0", "1", "2"], star_value: 1 },
          { id: "rec", name: "Recording", input_type: "COUNT", options: ["0", "1"], star_value: 2 },
        ],
      },
      {
        id: "c2", name: "Discipline", is_deduction: true,
        items: [
          { id: "late", name: "Late entry", input_type: "DEDUCTION", options: ["0", "1"], star_value: -1 },
        ],
      },
    ];
    expect(starTotals(cats, { lec: "3", rec: "1", late: "2" })).toEqual({ earned: 5, deducted: -2, total: 3 });
    expect(starRule(cats[0].items[1])).toBe("+2 each");
    expect(starRule({ id: "x", name: "Weekly test", input_type: "YESNO", options: ["No", "Yes"], star_value: 5 })).toBe("+5");
    expect(fmtStars(-2)).toBe("−2");
    expect(fmtStars(3)).toBe("+3");
  });
});

describe("first lecture time", () => {
  it("validates before saving", () => {
    const today = "2026-12-15";
    expect(validateFirstLecture({ date: today, time: "10:00" }, today, "08:00")).toBeNull();
    expect(validateFirstLecture({ date: today, time: "07:30" }, today, "08:00")).toMatch(/later than now/);
    expect(validateFirstLecture({ date: "2026-12-14", time: "10:00" }, today, "08:00")).toMatch(/over/);
    expect(validateFirstLecture({ date: "2026-12-16", time: "" }, today, "08:00")).toMatch(/Enter/);
    // A future day doesn't care about the time now.
    expect(validateFirstLecture({ date: "2026-12-16", time: "07:30" }, today, "08:00")).toBeNull();
  });

  it("routes its notification to the attendance screen", () => {
    expect(notificationHref({ record_type: "first_lecture", record_id: "x" })).toBe("/attendance");
  });
});

describe("dashboard notices", () => {
  const base: UpcomingLateArrival = {
    id: "1", staff_id: "s", name: "A", employee_code: null, department: null,
    date: "2026-12-15", expected_arrival: "16:30", reason: "r", submitted_at: null, arrived: true,
  };
  it("shows early leave as a leaving time, late arrival as by/arrived", () => {
    expect(noticeWhen({ ...base, kind: "EARLY_LEAVE" })).toBe("Leaving 4:30 PM");
    expect(noticeWhen(base)).toBe("Arrived");
    expect(noticeWhen({ ...base, arrived: false, expected_arrival: "10:40" })).toBe("by 10:40 AM");
  });
});

describe("rank list batches", () => {
  it("renders the batch pill in its colour", () => {
    render(<BatchPill row={{ batch_name: "11th Impulse", batch_color: "#DBEAFE" }} />);
    const pill = screen.getByText("11th Impulse");
    expect(pill).toHaveStyle({ backgroundColor: "#DBEAFE" });
  });

  it("renders nothing without a batch", () => {
    const { container } = render(<BatchPill row={{ batch_name: null, batch_color: null }} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("describes the tie-break order", () => {
    expect(tieBreakText({ stream: "PCB", order: ["Biology", "Physics", "Chemistry"] })).toBe(
      "Biology, then Physics, then Chemistry (PCB)",
    );
    expect(tieBreakText({ stream: "PCM", order: [] })).toBeNull();
    expect(tieBreakText(null)).toBeNull();
  });
});
