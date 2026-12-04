// Types for /api/v1/performance/* (backend: app/modules/analytics/services/performance_*.py)

export type AbsentMode = "A" | "B";
export type Trend = "rising" | "flat" | "falling" | null;

export interface Thresholds {
  attendance_high: number;
  attendance_medium: number;
  trend_flat_pp: number;
  ptm_attendance_low: number;
  ptm_falling_pp: number;
  matrix_participation_pct: number;
}

export interface EffectivePolicy {
  absent_mode: AbsentMode;
  mode_label: string;
  min_rank_attendance_pct: number;
  priority_subjects: string[];
  thresholds: Thresholds;
  sources: Record<string, string>;
  mode_source_label?: string;
  ptm_request_approval?: boolean;
  matrix_auto_close_days?: number;
}

export interface DataWarning {
  test_id: string;
  test_name: string;
  date: string | null;
  reason: string;
  rows: number;
}

export interface Period {
  from: string;
  to: string;
}

export interface PersonPct {
  student_id: string;
  name: string;
  pct: number | null;
  marks?: number | null;
}

export interface PerfMe {
  is_admin: boolean;
  batch_ids: string[] | null;
  /** Academy setting: teachers must request PTM reports (admin approves). */
  ptm_request_approval?: boolean;
  matrix_auto_close_days?: number;
  /** At or above this many students, PTM generation + PDF runs in the background. */
  background_from?: number;
}

export interface PerfBatch {
  batch_id: string;
  batch_name: string;
  students: number;
  tests: number;
}

export interface StudentHit {
  student_id: string;
  name: string;
  roll: string | null;
  batch_id: string;
  batch_name: string;
}

export interface TrendPoint {
  test_id: string;
  name: string;
  date: string | null;
  pct: number | null;
}

export interface StudentTestRow {
  test_id: string;
  name: string;
  date: string | null;
  max_marks: number;
  attended: boolean;
  marks: number | null;
  pct: number | null;
  subjects: { subject: string; max: number; marks: number | null; pct: number | null }[];
  batch_id: string;
  batch_name: string;
  batch_rank: number | null;
  batch_attended: number;
  batch_avg_pct: number | null;
  percentile: number | null;
}

export interface StudentProfile {
  student: {
    id: string;
    name: string;
    roll: string | null;
    enrollment_date: string | null;
    batches: { id: string; name: string }[];
  };
  period: Period;
  policy: EffectivePolicy;
  tiles: {
    conducted: number;
    attended: number;
    missed: number;
    attendance_pct: number | null;
    average_pct: number | null;
    class_attendance_pct: number | null;
    normalised: boolean;
  };
  tests: StudentTestRow[];
  missed: { test_id: string; name: string; date: string | null }[];
  trend: { points: TrendPoint[]; label: Trend; change_pp: number | null };
  subjects: { subject: string; points: TrendPoint[]; avg_pct: number | null; trend: Trend }[];
  tests_without_subject_marks: number;
  attendance_vs_marks: {
    points: (TrendPoint & { attended: boolean; week_class_attendance_pct: number | null })[];
    indicator: { attendance_band: string; marks_trend: Trend; message: string } | null;
  };
  warnings: DataWarning[];
}

export interface BatchTestStat {
  test_id: string;
  name: string;
  date: string | null;
  max_marks: number;
  conducted: number;
  attended: number;
  attendance_pct: number | null;
  avg_pct: number | null;
  topper: PersonPct | null;
  lowest: PersonPct | null;
}

export interface BatchStudentRow {
  student_id: string;
  name: string;
  roll: string | null;
  conducted: number;
  attended: number;
  attendance_pct: number | null;
  avg_pct: number | null;
  latest_pct: number | null;
  trend: Trend;
  attendance_band: string | null;
}

export interface BatchAnalysis {
  batch: { id: string; name: string };
  period: Period;
  policy: EffectivePolicy;
  kpis: {
    students: number;
    tests: number;
    avg_pct: number | null;
    attendance_pct: number | null;
    topper: PersonPct | null;
    lowest: PersonPct | null;
  };
  tests: BatchTestStat[];
  subjects: { subject: string; avg_pct: number | null; highest: PersonPct | null; lowest: PersonPct | null; tests: number }[];
  strongest_subject: string | null;
  weakest_subject: string | null;
  tests_without_subject_marks: number;
  distribution: { band: string; count: number }[];
  students: BatchStudentRow[];
  warnings: DataWarning[];
}

export interface AcademyAnalysis {
  period: Period;
  policy: EffectivePolicy;
  subjects: string[];
  batches: {
    batch_id: string;
    batch_name: string;
    students: number;
    tests: number;
    avg_pct: number | null;
    attendance_pct: number | null;
    topper_pct: number | null;
    subjects: Record<string, number | null>;
  }[];
  overall_subjects: Record<string, number | null>;
  monthly: { month: string; avg_pct: number | null }[];
  warnings: DataWarning[];
}

export interface BatchOverride {
  batch_id: string;
  batch_name: string;
  absent_mode: AbsentMode | null;
  min_rank_attendance_pct: number | null;
  priority_subjects: string[];
  thresholds: Partial<Thresholds>;
  effective: EffectivePolicy;
}

export interface PolicySettings {
  global: EffectivePolicy;
  defaults: { absent_mode: AbsentMode; min_rank_attendance_pct: number; thresholds: Thresholds };
  batch_overrides: BatchOverride[];
}

export interface PolicyUpdate {
  absent_mode?: AbsentMode | null;
  min_rank_attendance_pct?: number | null;
  priority_subjects?: string[] | null;
  thresholds?: Partial<Record<keyof Thresholds, number | null>> | null;
  ptm_request_approval?: boolean | null;
  matrix_auto_close_days?: number | null;
}

// ── Compiled rank list (Module 2) ──────────────────────────────────────────

export interface PickerTest {
  test_id: string;
  name: string;
  date: string | null;
  max_marks: number;
  results: number;
  attended: number;
  subjects: string[];
  void_reason: string | null;
}

export type CellState = "OK" | "AB" | "NA" | "NO_MARK";
export interface CompiledCell {
  state: CellState;
  marks?: number;
  pct?: number | null;
}

export interface CompiledRow {
  rank: number | null;
  status: "RANKED" | "UNRANKED";
  student_id: string;
  name: string;
  roll: string | null;
  cells: CompiledCell[];
  total: number | null;
  max_applicable: number | null;
  pct: number | null;
  attended: number;
  conducted: number;
  remarks: string | null;
  tie_break: string | null;
}

export interface CompiledTest {
  test_id: string;
  name: string;
  date: string | null;
  max_marks: number;
  subjects: { subject: string; max: number }[];
}

export interface CompiledResult {
  batch: { id: string; name: string };
  tests: CompiledTest[];
  excluded_tests: { test_id: string; name: string; date: string | null; reason: string }[];
  period: { from: string | null; to: string | null };
  mode: AbsentMode;
  mode_label: string;
  mode_source: string;
  min_rank_attendance_pct: number;
  priority_subjects: string[];
  tie_break: string;
  normalised: boolean;
  total_max: number;
  generated_at: string;
  generated_by: string;
  engine_version: string;
  overall: CompiledRow[];
  subjects: { subject: string; tests: string[]; rows: CompiledRow[] }[];
}

export interface CompiledSummary {
  id: string;
  name: string;
  batch_id: string;
  batch_name: string;
  tests: number;
  mode: AbsentMode;
  period: { from: string | null; to: string | null } | null;
  students: number;
  created_by: string | null;
  created_by_name: string;
  created_at: string;
  generated_at: string;
}

export interface CompiledSaved extends CompiledSummary {
  can_delete: boolean;
  status: {
    data_changed: boolean;
    changed_tests: string[];
    removed_tests: string[];
    current_mode: AbsentMode;
    mode_differs: boolean;
  };
  result: CompiledResult;
}

export interface RankChange {
  student_id: string;
  name: string;
  old_rank: number | null;
  new_rank: number | null;
  old_pct: number | null;
  new_pct: number | null;
  change: "added" | "removed" | "changed";
}

export interface CompiledRequest {
  batch_id: string;
  test_ids: string[];
  absent_mode?: AbsentMode | null;
  name?: string;
}

// ── PTM report (Module 3) ──────────────────────────────────────────────────

export type FlagColor = "red" | "amber" | "green" | "grey";
export type PtmState = "GENERATED" | "SHARED" | "DISCUSSED";
export type PtmStatus = "Improving" | "Stable" | "Declining" | "Not enough data";

export interface PtmPoint {
  name: string;
  date: string | null;
  pct: number | null;
  attended: boolean;
  batch_avg_pct?: number | null;
  week_class_attendance_pct?: number | null;
}

export interface PtmReportBody {
  student: { id: string; name: string; roll: string | null; joined: string | null };
  batch: { id: string; name: string };
  period: { from: string; to: string };
  mode: AbsentMode;
  mode_label: string;
  mode_note: string;
  standing: {
    rank: number | null;
    status: "RANKED" | "UNRANKED";
    remarks?: string | null;
    of: number;
    pct: number | null;
    total: number | null;
    max_applicable: number | null;
    attended: number;
    conducted: number;
    batch_avg_pct: number | null;
    top3: { rank: number; name?: string; pct: number | null }[];
  } | null;
  tests: {
    test_id: string;
    name: string;
    date: string | null;
    max_marks: number;
    attended: boolean;
    marks: number | null;
    pct: number | null;
    batch_avg_pct: number | null;
    rank: number | null;
    of: number;
  }[];
  compact: boolean;
  subjects: { subject: string; points: PtmPoint[]; avg_pct: number | null; batch_avg_pct: number | null }[];
  attendance: {
    basis: "class" | "test";
    pct: number | null;
    tests_conducted: number;
    tests_attended: number;
    test_attendance_pct: number | null;
    class: { present: number; absent: number; pct: number | null; weekly: { week: string; pct: number | null }[] } | null;
    missed: { name: string; date: string | null }[];
  };
  attendance_vs_marks: { points: PtmPoint[]; sentence: string | null };
  /** Teacher view: full insight. Parent view: only status + suggestion. */
  insight: {
    status: PtmStatus;
    color?: FlagColor;
    code?: string;
    talking_point?: string;
    why?: string;
    change_pp?: number | null;
    weakest_subject?: string | null;
    suggestion?: string | null;
  };
  messages: string[];
  excluded_tests?: { name: string; date: string | null; reason: string }[];
  generated_by?: string;
  data_as_of?: string;
  notes?: string | null;
}

export interface PtmSummary {
  id: string;
  code: string;
  student_id: string;
  student_name: string;
  batch_id: string;
  batch_name: string;
  period_from: string;
  period_to: string;
  state: PtmState;
  flag_color: FlagColor | null;
  mode: AbsentMode;
  status_label: PtmStatus | null;
  generated_at: string;
  created_by: string | null;
  created_by_name: string;
  shared_with: string | null;
  shared_with_name: string | null;
  shared_at: string | null;
  discussed_at: string | null;
}

export interface PtmEdits {
  talking_point: string | null;
  notes: string | null;
  outcome: string | null;
  include_notes_in_pdf: boolean;
  include_talking_point_in_pdf: boolean;
}

export interface PtmDetail extends PtmSummary {
  status: { outdated: boolean; changed_tests: string[]; new_tests: string[]; removed_tests: string[] };
  report: PtmReportBody;
  edits?: PtmEdits;
  can_delete?: boolean;
  can_share?: boolean;
}

export interface PtmBatchSummary {
  batch: { id: string; name: string };
  period: { from: string; to: string };
  mode_label: string;
  tests: number;
  counts: Record<FlagColor, number>;
  students: {
    student_id: string;
    name: string;
    roll: string | null;
    color: FlagColor;
    status: PtmStatus;
    code: string;
    why: string;
    average_pct: number | null;
    rank: number | null;
    attendance_pct: number | null;
    attendance_basis: "class" | "test";
    tests_attended: number;
    tests_conducted: number;
    latest_report: { id: string; state: PtmState; generated_at: string; period_from: string; period_to: string } | null;
  }[];
  warnings: DataWarning[];
}

export interface PtmPeriod {
  preset?: "1m" | "2m";
  date_from?: string;
  date_to?: string;
}

// ── MATRIX competition (Module 4) ──────────────────────────────────────────

export type MatrixState = "DRAFT" | "ACTIVE" | "CLOSED";

export interface MatrixPerson {
  student_id: string;
  name: string;
  roll: string | null;
  counts_from: string | null;
  left_on: string | null;
}

export interface MatrixGroupView {
  id: string;
  name: string;
  emoji: string | null;
  color: string | null;
  members: MatrixPerson[];
}

export interface MatrixRow {
  group_id: string;
  name: string;
  emoji: string | null;
  color: string | null;
  rank: number | null;
  previous_rank: number | null;
  movement: number | null;
  score: number;
  pct_of_max: number | null;
  total_marks: number;
  max_possible: number;
  attended_slots: number;
  total_slots: number;
  participation_pct: number | null;
  eligible: boolean;
  reason: string | null;
  members: (MatrixPerson & { attended: number; conducted: number; total: number | null; pct: number | null; cells: CompiledCell[] })[];
  per_test: (number | null)[];
  /** Cumulative group score after each test (for the progress chart). */
  progress?: (number | null)[];
}

export interface MatrixLeaderboard {
  mode: AbsentMode;
  mode_label: string;
  formula: string;
  participation_min: number | null;
  tests: { test_id: string; name: string; date: string | null; max_marks: number }[];
  excluded_tests: { name: string; date: string | null; reason: string }[];
  rows: MatrixRow[];
  winners: string[];
}

export interface MatrixWinner {
  group_id: string;
  name: string;
  emoji: string | null;
  color: string | null;
  score: number;
  pct_of_max: number | null;
  members: { name: string; roll: string | null }[];
}

export interface MatrixSummary {
  id: string;
  name: string;
  batch_id: string;
  batch_name: string;
  month: string;
  state: MatrixState;
  group_size: number;
  allow_plus_one: boolean;
  absent_mode: AbsentMode;
  mode_label: string;
  mode_source: string;
  min_participation_pct: number;
  test_rule: "MONTH" | "MANUAL";
  test_ids: string[];
  start_date: string;
  end_date: string;
  teacher_user_id: string | null;
  teacher_name: string | null;
  locked_at: string | null;
  closed_at: string | null;
  winners: MatrixWinner[];
}

export interface MatrixDetail extends MatrixSummary {
  groups: MatrixGroupView[];
  unassigned: MatrixPerson[];
  issues: string[];
  name_pool: string[];
  plan: number[] | null;
  closed_by_name: string | null;
  can_admin: boolean;
  can_edit_groups: boolean;
  leaderboard: MatrixLeaderboard;
  auto_closed?: boolean;
  /** Day an active competition closes by itself (null = admin closes by hand). */
  auto_close_on?: string | null;
}

export interface MatrixGroupDraft {
  id?: string;
  key: string;
  name: string;
  emoji: string | null;
  color: string | null;
  student_ids: string[];
}

export interface MatrixCreate {
  batch_id: string;
  month: string;
  group_size: number;
  allow_plus_one: boolean;
  absent_mode?: AbsentMode | null;
  min_participation_pct?: number | null;
  teacher_user_id?: string | null;
}

// ── PTM requests + background jobs (slice 5) ───────────────────────────────

export type PtmRequestState = "REQUESTED" | "APPROVED" | "REJECTED" | "CANCELLED";

export interface PtmRequestView {
  id: string;
  state: PtmRequestState;
  batch_id: string;
  batch_name: string;
  student_ids: string[];
  student_names: string[];
  whole_batch: boolean;
  period: { from: string; to: string };
  reason: string | null;
  requested_by: string;
  requested_by_name: string;
  requested_at: string;
  decided_by_name: string | null;
  decided_at: string | null;
  decision_note: string | null;
  report_ids: string[];
  job_id: string | null;
  mine: boolean;
}

export type PerfJobState = "QUEUED" | "RUNNING" | "DONE" | "FAILED" | "EXPIRED";

export interface PerfJobView {
  id: string;
  kind: string;
  state: PerfJobState;
  phase: string | null;
  total: number;
  done: number;
  percent: number;
  batch_id: string | null;
  batch_name: string | null;
  students: number | null;
  period: { from: string | null; to: string | null };
  file_name: string | null;
  downloadable: boolean;
  error: string | null;
  result: { count: number; report_ids: string[] } | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  expires_at: string | null;
}
