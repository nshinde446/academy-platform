import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MatrixLeaderboardView } from "@/app/(dashboard)/performance/_components/matrix-leaderboard";
import { layoutIssues, moveStudent, movementText, nameError, pickName } from "@/app/(dashboard)/performance/_lib/matrix";
import type { MatrixDetail, MatrixGroupDraft, MatrixLeaderboard, MatrixRow } from "@/app/(dashboard)/performance/_schemas/performance";

function row(p: Partial<MatrixRow>): MatrixRow {
  return {
    group_id: "g", name: "G", emoji: "🐯", color: "#ef4444", rank: 1, previous_rank: 1, movement: 0,
    score: 0, pct_of_max: null, total_marks: 0, max_possible: 0, attended_slots: 10, total_slots: 12,
    participation_pct: 83.3, eligible: true, reason: null, members: [], per_test: [], ...p,
  };
}

const LB: MatrixLeaderboard = {
  mode: "B",
  mode_label: "Absent Mode: B (Excluded, ranked by average %)",
  formula: "Option B: group score = total marks earned in attended tests / total marks available in attended tests × 100",
  participation_min: 60,
  tests: [{ test_id: "t1", name: "Test 1", date: "2026-11-03", max_marks: 100 }],
  excluded_tests: [],
  rows: [
    row({
      group_id: "bb", name: "Brain Blasters", score: 79.6, rank: 1, movement: 1, total_marks: 796,
      members: [{ student_id: "s1", name: "Diya", roll: "R1", counts_from: null, left_on: null, attended: 4, conducted: 4, total: 364, pct: 91, cells: [{ state: "OK", marks: 90 }] },
                { student_id: "s2", name: "Esha", roll: null, counts_from: null, left_on: null, attended: 3, conducted: 4, total: 207, pct: 69, cells: [{ state: "AB" }] }],
      per_test: [90],
    }),
    row({ group_id: "tt", name: "Thunder Tigers", emoji: "🧠", score: 68.5, rank: 2, movement: -1, total_marks: 685 }),
    row({ group_id: "zz", name: "Zesty Zeniths", score: 95, rank: null, movement: null, eligible: false, reason: "Below participation minimum", participation_pct: 40, attended_slots: 4, total_slots: 10 }),
  ],
  winners: ["bb"],
};

describe("matrix helpers", () => {
  it("mirrors the server size rules with exact messages", () => {
    expect(layoutIssues([5, 5, 3], 0, 5, false)).toEqual([]);
    expect(layoutIssues([5, 4, 4], 2, 5, false)).toEqual(
      expect.arrayContaining(["2 students are not in a group yet.", "Only one group may have fewer than 5 members (2 do)."]),
    );
    expect(layoutIssues([5, 2], 0, 5, false)).toContain("A smaller group needs at least 3 members.");
    expect(layoutIssues([6, 5], 0, 5, true)).toEqual([]);
    expect(layoutIssues([6, 6], 0, 5, true)).toContain("Only one group may have 6 members (2 do).");
    expect(layoutIssues([], 6, 5, false)).toContain("Create at least one group.");
  });
  it("picks unused pool names and validates custom names", () => {
    expect(pickName(["A team", "B team"], ["a TEAM"], () => 0)).toBe("B team");
    expect(pickName(["A team"], ["A team"])).toBeNull();
    expect(nameError("TT", [])).toMatch(/3–30/);
    expect(nameError("Thunder Tigers", ["thunder tigers"])).toMatch(/already/);
    expect(nameError("Thunder Tigers", [])).toBeNull();
  });
  it("moves students between groups and the pool", () => {
    const g: MatrixGroupDraft[] = [
      { key: "a", name: "A", emoji: null, color: null, student_ids: ["s1", "s2"] },
      { key: "b", name: "B", emoji: null, color: null, student_ids: [] },
    ];
    const m = moveStudent(g, "s1", "b");
    expect(m[0].student_ids).toEqual(["s2"]);
    expect(m[1].student_ids).toEqual(["s1"]);
    expect(moveStudent(m, "s1", null).flatMap((x) => x.student_ids)).toEqual(["s2"]);
    expect(movementText(2)).toEqual({ arrow: "▲2", label: "Up 2" });
    expect(movementText(-1).label).toBe("Down 1");
  });
});

describe("MatrixLeaderboardView", () => {
  it("shows the podium, movement, ineligible groups, the formula and group detail", async () => {
    const user = userEvent.setup();
    render(<MatrixLeaderboardView lb={LB} />);
    expect(screen.getByLabelText("Top three groups")).toBeInTheDocument();
    expect(screen.getAllByText("79.60%").length).toBeGreaterThan(0);
    expect(screen.getByLabelText("Up 1")).toBeInTheDocument();
    expect(screen.getByLabelText("Down 1")).toBeInTheDocument();
    expect(screen.getByText("Below participation minimum")).toBeInTheDocument();
    expect(screen.getByText(/total marks earned in attended tests/)).toBeInTheDocument();
    expect(screen.getByText(/at least 60% of member-test slots/)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Brain Blasters/ }));
    const detail = screen.getByText("Group score per test").closest("table")!;
    expect(within(detail).getByText("AB")).toHaveClass("italic");
    expect(within(detail).getByText("91.00%")).toBeInTheDocument();
  });

  it("explains an empty leaderboard before any test", () => {
    render(<MatrixLeaderboardView lb={{ ...LB, tests: [], rows: [row({ name: "Solo", rank: 1 })] }} />);
    expect(screen.getByText(/fills in as tests are uploaded/)).toBeInTheDocument();
  });
});

// ── group builder ───────────────────────────────────────────────────────────

const saveGroups = vi.fn();
const lock = vi.fn();
vi.mock("@/components/ui/toast", () => ({ useToast: () => ({ success: vi.fn(), error: vi.fn(), info: vi.fn() }) }));
vi.mock("@/app/(dashboard)/performance/_hooks/use-performance", () => ({
  useMatrixActions: () => ({
    saveGroups: { mutateAsync: saveGroups, isPending: false },
    lock: { mutateAsync: lock, isPending: false },
  }),
  fetchMatrixSuggestion: vi.fn(),
}));

import { MatrixGroupBuilder } from "@/app/(dashboard)/performance/_components/matrix-group-builder";

const people = ["Aarav", "Bhavna", "Chirag", "Diya", "Esha", "Farhan"].map((n, i) => ({
  student_id: `s${i}`, name: n, roll: null, counts_from: null, left_on: null,
}));

const DETAIL = {
  id: "c1", state: "DRAFT", group_size: 5, allow_plus_one: true, mode_label: "Absent Mode: B",
  groups: [{ id: "g1", name: "Thunder Tigers", emoji: "🐯", color: "#ef4444", members: people.slice(0, 5) }],
  unassigned: [people[5]], issues: [], name_pool: ["Brain Blasters"], plan: [6],
} as unknown as MatrixDetail;

beforeEach(() => {
  saveGroups.mockReset().mockResolvedValue({});
  lock.mockReset().mockResolvedValue({});
});

describe("MatrixGroupBuilder", () => {
  it("blocks Lock until everyone is placed, then saves and locks", async () => {
    const user = userEvent.setup();
    render(<MatrixGroupBuilder d={DETAIL} branchId="br1" />);
    expect(screen.getByText(/1 student is not in a group yet\./)).toBeInTheDocument();
    const lockBtn = screen.getByRole("button", { name: /Lock & Start/ });
    expect(lockBtn).toBeDisabled();

    await user.selectOptions(screen.getByLabelText("Move Farhan"), "g1");
    expect(screen.queryByText(/not in a group yet/)).not.toBeInTheDocument();
    expect(screen.getByText("6/5 members")).toBeInTheDocument(); // the admin's +1 option
    expect(lockBtn).toBeEnabled();

    await user.click(lockBtn);
    await user.click(await screen.findByRole("button", { name: "Lock & Start" }));
    expect(saveGroups).toHaveBeenCalledWith([
      expect.objectContaining({ id: "g1", name: "Thunder Tigers", student_ids: ["s0", "s1", "s2", "s3", "s4", "s5"] }),
    ]);
    expect(lock).toHaveBeenCalled();
  });

  it("flags duplicate group names and disables saving", async () => {
    const user = userEvent.setup();
    render(<MatrixGroupBuilder d={DETAIL} branchId="br1" />);
    await user.click(screen.getByRole("button", { name: /Add group/ }));
    const name2 = screen.getByLabelText("Name of group 2");
    expect(name2).toHaveValue("Brain Blasters");
    await user.clear(name2);
    await user.type(name2, "thunder tigers");
    expect(screen.getAllByText("Name already used")).toHaveLength(2); // both clashing cards flag it
    expect(screen.getByRole("button", { name: /Save/ })).toBeDisabled();
  });
});
