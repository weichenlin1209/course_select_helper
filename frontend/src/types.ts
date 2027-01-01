export type Status = 'PASSED' | 'IN_PROGRESS' | 'PLANNED' | 'FAILED' | 'WAIVED' | 'NO_STATUS';
export type Category = 'REQUIRED' | 'CORE_ELECTIVE' | 'ELECTIVE' | 'EXTERNAL' | 'GEN_ED' | 'PE';

export interface TimetableInfo {
  year: string;
  query_code: string;
  lookup_code: string;
  course_name: string;
  required_elective: string;
  credits: string;
  class_time_raw: string;
  class_time: string;
  slots: ScheduleSlot[];
  classroom: string;
  teacher: string;
  offered_dept: string;
  language: string;
  notes: string;
  syllabus_url: string;
}

export interface Course {
  id: number;
  course_code: string;
  name: string;
  credits: number;
  category: Category;
  tags: string[];
  status: Status;
  semester: string | null;
  prerequisites: string[];
  notes: string | null;
  timetable_info?: TimetableInfo | null;
  timetable_synced_at?: string | null;
  created_at?: string | null;
  updated_at?: string | null;
}

export interface Allocation {
  bucket_id: string;
  bucket_name: string;
  credits: number;
  kind: string;
}

export interface CourseAudit {
  id: number | null;
  course_code: string;
  name: string;
  credits: number;
  category: string;
  tags: string[];
  status: string;
  semester: string | null;
  prerequisites: string[];
  allocations: Allocation[];
  counted_credits: number;
  wasted_credits: number;
  voided: boolean;
  split: boolean;
  allocation_log: string;
  warnings: string[];
}

export interface AllocatedCourse { course_id: number | null; name: string; credits: number; }

export interface BucketResult {
  bucket_id: string;
  name: string;
  parent_id: string | null;
  kind: string;
  priority: number;
  min_credits: number | null;
  max_credits: number | null;
  min_courses: number | null;
  max_courses: number | null;
  counts_toward_total: boolean;
  overflow_target: string | null;
  allocated_credits: number;
  direct_credits: number;
  deficit_credits: number;
  allocated_courses: AllocatedCourse[];
  allocated_courses_count: number;
  deficit_courses_count: number;
  deficit_courses: string[];
  passed: boolean;
  matched: number;
  kept: string[];
  voided: string[];
}

export interface GateResult {
  gate_id: string;
  name: string;
  course_code: string | null;
  course_names: string[];
  passed: boolean;
  satisfied_by: string | null;
}

export interface AuditResult {
  ruleset_id: number | null;
  ruleset_name: string;
  include_statuses: string[];
  active_flags: string[];
  effective_total_min_credits: number;
  total_valid_credits: number;
  total_deficit_credits: number;
  free_credit_hint: number | null;
  passed: boolean;
  buckets: BucketResult[];
  gates: GateResult[];
  courses: CourseAudit[];
}

export interface GateState {
  gate_id: string;
  name: string;
  course_code: string | null;
  course_names: string[];
  passed: boolean;
}

export interface RulesetSummary {
  id: number;
  schema_version: number;
  applicable_year: string;
  name: string;
  total_min_credits: number;
  extra_credit_flags: Record<string, number>;
  is_active: boolean;
  source_file: string | null;
  content_hash: string | null;
  bucket_count: number;
  gate_count: number;
}

export interface Candidate {
  course_code: string;
  name: string;
  credits: number;
  category: Category;
  tags: string[];
  prerequisites: string[];
}

export interface CandidateAnalysis {
  candidate: Candidate & { status?: string };
  label: string;
  leverage: number | null;
  counted_credits: number;
  wasted_credits: number;
  fills_buckets: { bucket_id: string; name: string; deficit_before: number; deficit_after: number; deficit_courses_before: string[]; deficit_courses_after: string[] }[];
  total_before: number;
  total_after: number;
  total_delta: number;
  reduces_total_deficit: boolean;
  warnings: string[];
  allocation_log: string;
  allocations: Allocation[];
  note: string | null;
}

export interface SimulateOut {
  base: AuditResult;
  combined: AuditResult;
  analyses: CandidateAnalysis[];
  free_credit_hint_after: number | null;
}

export interface ScheduleSlot {
  day: number;
  periods: string[];
}

export interface SchedulePlacement {
  id: number;
  semester: string;
  course_id: number;
  slots: ScheduleSlot[];
  classroom: string | null;
  source: 'scraped' | 'manual';
  course_status: Status | null;
}

export interface TimetableCandidate {
  course: Course;
  placement: SchedulePlacement | null;
}

export interface TimetableConflict {
  day: number;
  period: string;
  course_ids: number[];
  course_names: string[];
}

export interface TimetableView {
  year: string;
  candidates: TimetableCandidate[];
  placements: SchedulePlacement[];
  conflicts: TimetableConflict[];
}

export interface TimetableSyncResult {
  year: string;
  scanned: number;
  synced: { course_id: number; course_code: string; lookup_code: string; class_time_raw: string; class_time: string; slots: ScheduleSlot[] }[];
  not_found: { course_id: number; course_code: string }[];
  failed: { course_id: number; course_code: string; reason: string }[];
}

export type ViewKey = Category | 'ALL' | 'SCHEDULE';
