export type Role = "admin" | "student" | "advisor";
export type Lang = "ar" | "en";

export interface User {
  id: number;
  email: string;
  username?: string | null;
  full_name: string;
  university_id: string;
  role: Role;
  preferred_lang: Lang;
  active_dataset_id: number | null;
}

export interface Dataset {
  id: number;
  slug: string;
  label_en: string;
  label_ar: string;
  term: string;
  semester_type?: "first" | "second" | "summer";
  is_default: number;
  has_seats: number;
  catalog_filename?: string;
  timetable_filename?: string;
  guide_filename?: string;
  course_count?: number;
  section_count?: number;
  article_count?: number;
}

export interface Citation {
  article: number;
  page: number | null;
  title: string;
  quote: string;
  verified_verbatim?: boolean;
}

export interface SectionInfo {
  code: string;
  name?: string;
  timetable_name?: string;
  credits?: number;
  difficulty?: number;
  section: string;
  days: string;
  start_time: string;
  end_time: string;
  start_min: number | null;
  end_min: number | null;
  room: string;
  instructor: string;
  seats: number | null;
  seats_known: number;
  has_time?: boolean;
  status?: string;
}

export interface PlanCourse {
  id?: number;
  raw_code: string;
  catalog_code: string;
  equivalent_code: string;
  name: string;
  credits: number;
  grade: string;
  status: string;
  term: string;
  bucket: string;
  confidence?: number;
  needs_confirmation?: number | boolean;
  note?: string;
  include_in_kb?: number | boolean;
}

export type AiMode = "local_binary" | "cli_agent" | "gemini" | "claude" | "codex";
export type CliBinary = string;

export interface DetectedCliBinary {
  name: string;
  installed: boolean;
  path?: string | null;
}

export interface AiConfig {
  mode: AiMode;
  cli_binary: CliBinary;
  model: string;
  base_url: string;
  has_api_key: boolean;
  detected_cli_binaries: DetectedCliBinary[] | Record<string, boolean>;
  updated_at: string;
}

export interface StandingDetail {
  gpa: number;
  gpa_raw: number;
  gpa_credits: number;
  passed_plan_hours: number;
  exempt_hours: number;
  completed_hours: number;
  completed_hours_without_remedial?: number;
  in_progress_hours: number;
  on_probation: boolean;
  standing: string;
  classification_ar: string;
  classification_en: string;
  passed_grades: Record<string, string>;
  failed_codes: string[];
  in_progress_codes: string[];
  retaking_failed_codes: string[];
  withdrawn_codes: string[];
  incomplete_codes: string[];
  repeated_codes: string[];
  max_credits: number;
  max_credits_with_advisor: number;
  max_hard_courses: number;
}

export interface GpaVerification {
  status: "verified" | "suspected_tampering_or_ocr_error" | "no_printed_baseline";
  trust_printed_values: boolean;
  gpa_mismatch: boolean;
  hours_mismatch: boolean;
  gpa_tolerance: number;
  summary_ar: string;
  summary_en: string;
  comparison: {
    printed_gpa: number | null;
    computed_gpa: number;
    gpa_delta: number | null;
    printed_hours: number | null;
    computed_hours_with_exempt: number;
    computed_hours_plan_only: number;
    remedial_99_hours: number;
    hours_delta: number | null;
  };
  excluded_breakdown: {
    code: string;
    name: string;
    credits: number;
    grade: string;
    category: string;
    article: number;
    reason_ar: string;
    reason_en: string;
  }[];
}

export interface StudyPlan {
  id: number;
  student_id: number;
  dataset_id: number;
  original_filename: string;
  status: "pending_confirmation" | "confirmed" | "deleted";
  header_redacted_image: string;
  parser_method: string;
  printed_gpa: number | null;
  printed_hours: number | null;
  plan_total_hours: number;
  computed_gpa: number;
  computed_completed_hours: number;
  computed_passed_plan_hours: number;
  computed_exempt_hours: number;
  computed_in_progress_hours: number;
  standing: string;
  questions: string[];
  warnings: string[];
  warnings_ar?: string[];
  questions_ar?: string[];
  bucket_summary: Record<string, { required: number; completed: number }>;
  injection_flags: string[];
  courses: PlanCourse[];
  standing_detail: StandingDetail;
  gpa_verification?: GpaVerification;
  created_at: string;
  confirmed_at: string | null;
}

export interface EligibilityCourse {
  code: string;
  name: string;
  credits: number;
  difficulty: number;
  category: string;
  status: "allowed" | "conditional" | "repeatable" | "in_progress" | "blocked" | "completed";
  rule_codes: string[];
  reasons_ar: string[];
  reasons_en: string[];
  citations: Citation[];
  sections: SectionInfo[];
  alternate_offerings: { code: string; name: string; credits: number }[];
  notes: string;
  prior_grade: string | null;
}

export interface SuggestedSchedule {
  rank: number;
  total_credits: number;
  hard_courses_count: number;
  max_hard_courses: number;
  campus_days_count?: number;
  campus_days?: string[];
  rule_violations: { rule: string; article: number; course: string; message: string }[];
  is_valid_all_rules: boolean;
  preferences_satisfied: string[];
  preferences_unsatisfied: string[];
  conditional_notes: string[];
  sections: SectionInfo[];
  citations: Citation[];
}

export interface BuildScheduleResponse {
  id: number;
  intent: {
    ai_mode: string;
    outbound_ai_log_id: number;
    sanitized_text: string;
    conditions: Record<string, unknown>;
    preferences: Record<string, unknown>;
    understood_items: { kind: "condition" | "preference"; text_en: string; text_ar: string }[];
    injection_flags: string[];
    injection_notice_ar: string;
    injection_notice_en: string;
  };
  standing: StandingDetail;
  explanations: { ar: string; en: string };
  assistant_reply_ar?: string;
  assistant_reply_en?: string;
  ai_provider_used?: string;
  used_configured_ai?: boolean;
  target_credits_effective: number;
  rule_max_credits: number;
  rule_min_credits: number;
  on_probation: boolean;
  schedules: SuggestedSchedule[];
  notices_ar: string[];
  notices_en: string[];
}

export interface ChatSession {
  id: number;
  student_id?: number;
  status: "waiting" | "active" | "completed";
  topic: string;
  share_name_consent: boolean | number;
  share_grades_consent: boolean | number;
  created_at: string;
  accepted_at?: string | null;
  completed_at?: string | null;
  my_rating?: number | null;
  my_rating_description?: string | null;
  student?: {
    anonymous_alias: string;
    name_shared: boolean;
    grades_shared: boolean;
    full_name?: string;
    academic_summary?: {
      gpa: number;
      completed_hours: number;
      standing: string;
      courses: {
        code: string;
        name: string;
        credits: number;
        grade: string;
        status: string;
        term: string;
      }[];
    };
  };
}

export interface ChatMessage {
  id: number;
  session_id: number;
  sender_id: number;
  sender_role: Role;
  content: string;
  created_at: string;
}
