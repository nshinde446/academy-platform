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
}
