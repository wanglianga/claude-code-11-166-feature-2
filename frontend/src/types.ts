export type Role =
  | 'student'
  | 'counselor'
  | 'college_admin'
  | 'requirement_reviewer'
  | 'registrar'
  | 'course_owner'
  | 'inbox_clerk'

export interface User {
  id: number
  username: string
  display_name: string
  role: Role
  department_id: number | null
  reviewer_node_id: number | null
  program_id: number | null
}

export interface Course {
  id: number
  code: string
  name: string
  half_credits: number
}

export interface RequirementNode {
  id: number
  code: string
  title: string
  node_type: 'all' | 'at_least' | 'credits' | 'leaf'
  parent_id: number | null
  min_groups: number | null
  min_half_credits: number | null
  allowed_course_codes: string | null
  sort_order: number
}

export interface GradeFact {
  id: number
  student_id: number
  course_code: string
  status: 'passed' | 'failed' | 'in_progress' | 'unknown'
  half_credits: number
  attempt: number
  term: string
  recorded_day: number
  voided: boolean
  note: string | null
}

export interface Candidate {
  id: number
  student_id: number
  program_id: number
  node_code: string
  course_code: string
  status: string
  submitted_by: number
  submitted_day: number
  decided_day: number | null
  decision_note: string | null
}

export interface CandidateStage {
  candidate_id: number
  node_code: string
  course_code: string
  status: string
  stage: string
  next_step: string
  submitted_day: number
  decided_day: number | null
  note: string | null
}

export interface Approval {
  id: number
  student_id: number
  program_id: number
  node_code: string
  course_codes: string
  status: string
  reviewer_id: number
  created_day: number
  withdrawn_day: number | null
  note: string | null
}

export interface TreeNodeResult {
  code: string
  title: string
  node_type: string
  satisfied: boolean
  half_credits: number
  half_credit_gap: number | null
  reason: string
  exempted: boolean
  courses: string[]
  children: TreeNodeResult[]
  min_half_credits?: number | null
}

export interface FormalReview {
  id: number
  student_id: number
  program_id: number
  status: string
  created_day: number
  confirmed_day: number | null
  allocation_json: string | null
  result_note: string | null
  basis_voided_day: number | null
}

export interface CorrectionTodo {
  id: number
  student_id: number
  review_id: number | null
  kind: string
  detail: string
  status: string
  created_day: number
}

export interface Objection {
  id: number
  student_id: number
  review_id: number | null
  content: string
  status: string
  created_day: number
  answer: string | null
}

export interface AuditLog {
  id: number
  student_id: number | null
  actor_id: number
  day: number
  action: string
  detail: string
}

export interface Substitution {
  id: number
  student_id: number
  program_id: number
  target_node_code: string
  source_course_code: string
  status: string
  created_day: number
  revoked_day: number | null
  reason: string | null
}

export interface Exemption {
  id: number
  student_id: number
  program_id: number
  node_code: string
  status: string
  created_day: number
  revoked_day: number | null
  reason: string | null
}

export interface LeafInfo {
  code: string
  title: string
  allowed_codes: string[]
  substituted_codes: string[]
  approved_codes: string[]
}

export interface AuditState {
  student_id: number
  program_id: number
  passed_courses: { course_code: string; half_credits: number; attempt: number; term: string }[]
  in_progress_courses: string[]
  formal_allocation: Record<string, string[]>
  tree_results: TreeNodeResult[]
  leaves_info?: LeafInfo[]
  problems: string[]
  formal_reviews: FormalReview[]
  correction_todos: CorrectionTodo[]
}

// ---------------------------------------------------------------------------
// Transcript / GPA / correction domain (feature-2)
// ---------------------------------------------------------------------------
export type GpaPolicy = 'highest_valid' | 'latest_valid'

export interface TxAttempt {
  id: number
  student_id: number
  course_code: string
  course_name: string
  credits: number
  term: string
  term_order: number
  attempt_no: number
  score: number | null
  attendance_state: 'graded' | 'withdrawn' | 'in_progress' | 'unknown'
  lifecycle: 'active' | 'superseded' | 'revoked'
  recorded_day: number
  exam_session: string | null
  source: string
  correction_item_id: number | null
  correction_of_id: number | null
  note: string | null
}

export interface TxTotals {
  counted_credits: number
  earned_credits: number
  points_num: number
  points_den: number
  gpa_exact: string | null
  gpa_display: string | null
  has_gpa: boolean
}

export interface TxLine {
  course_code: string
  course_name: string
  credits: number
  attempt_id: number | null
  term: string
  term_order: number
  attempt_no: number
  score: number
  grade_point: number
  points: number
  earned: boolean
  basis: string
  exam_session: string | null
  is_virtual: boolean
  correction_item_id: number | null
}

export interface TxExcluded {
  course_code: string
  course_name: string
  credits: number
  attempt_id: number | null
  term: string
  attempt_no: number
  score: number | null
  attendance_state: string
  lifecycle: string
  reason: string
}

export interface TxSnapshot {
  student_id: number
  policy: GpaPolicy
  policy_label: string
  lines: TxLine[]
  excluded: TxExcluded[]
  totals: TxTotals
  payload_hash?: string
}

export interface TxEvidence {
  id: number
  item_id: number
  provider_id: number
  provider_name: string
  provider_role: string
  kind: string
  title: string
  content: string
  fact_value: Record<string, unknown> | null
  created_day: number
}

export interface TxItem {
  id: number
  case_id: number
  item_no: string
  student_id: number
  student_name: string
  course_code: string
  target_attempt_id: number | null
  target_attempt: TxAttempt | null
  group_id: number | null
  group_no: string | null
  group_description: string | null
  issue_type: string
  claim: string
  requested_value: Record<string, unknown> | null
  status: string
  proposed_value: Record<string, unknown> | null
  approved_by: number | null
  approved_by_name: string | null
  approved_day: number | null
  decision_note: string | null
  student_response: string | null
  moved_from_case_id: number | null
  released_doc_id: number | null
  created_day: number
  materials: TxEvidence[]
}

export interface TxGroup {
  id: number
  group_no: string
  kind: string
  description: string
}

export interface TxCase {
  id: number
  case_no: string
  title: string
  primary_student_id: number
  primary_student_name: string
  policy: GpaPolicy
  policy_label: string
  release_protocol: string
  status: 'open' | 'released'
  created_by: number
  created_day: number
  deadline_day: number | null
  released_day: number | null
  released_at: string | null
  release_note: string | null
  prompt_state: string
  prompt_day: number | null
  prompt_note: string | null
  split_to_case_id: number | null
  moved_from_case_id: number | null
  group_count: number
  item_count: number
  released_document_ids: number[]
  released_doc_nos: string[]
  created_at: string
  groups?: TxGroup[]
  items?: TxItem[]
}

export interface TxDocument {
  id: number
  doc_no: string
  verify_code: string
  student_id: number
  student_name: string
  case_id: number | null
  kind: string
  policy: GpaPolicy
  policy_label: string
  status: 'current' | 'pending_correction' | 'superseded'
  sequence_no: number
  title: string
  issued_day: number
  issued_at: string | null
  effective_day: number
  pending: TxPending[]
  replaces_doc_id: number | null
  replaced_by_doc_id: number | null
  payload_hash: string
  content_hash: string
  snapshot: TxSnapshot
  note: string | null
  html_url: string
  verify_url: string
}

export interface TxPending {
  item_no: string
  course_code: string
  issue_type: string
  status: string
  summary: string
  group_no?: string | null
  case_no?: string
}

export interface TxImpact {
  student_id: number
  student_name: string
  policy: GpaPolicy
  policy_label: string
  required_credits: number
  current: TxSnapshot
  earned_credit_gap: number
  gap_reasons: { course_code: string; course_name: string; credits: number; score?: number; reason: string }[]
  preview_only_totals: TxTotals | null
  open_cases: TxCase[]
  formal_reviews: { id: number; status: string; created_day: number; confirmed_day: number | null; basis_voided_day: number | null; result_note: string | null }[]
  correction_todos: CorrectionTodo[]
  documents: TxDocument[]
  statement: string
}

export interface TxRegistration {
  id: number
  reg_no: string
  inbox_item_id: number
  recipient: string
  clerk_id: number
  student_id: number | null
  student_name: string
  gpa_display: string | null
  earned_credits: number | null
  state: 'registered' | 'confirmed' | 'replaced'
  note: string | null
  registered_day: number
  registered_at: string | null
  confirmed_day: number | null
  replaces_id: number | null
  replaced_by_id: number | null
}

export interface TxInboxItem {
  id: number
  receipt_no: string
  source: 'internal' | 'external'
  doc_id: number | null
  external_doc_no: string | null
  student_id: number | null
  student_name: string
  policy: string | null
  kind: string
  issued_day: number | null
  pending: TxPending[]
  snapshot: TxSnapshot
  payload_hash: string
  received_day: number
  registrations: TxRegistration[]
}

export interface TxHoldings {
  holdings: { recipient: string; student_id: number | null; registration: TxRegistration }[]
  registrations: TxRegistration[]
  notices: { id: number; notice_no: string; doc_id: number | null; inbox_item_id: number | null; recipient: string; status: string; day: number; acknowledged_day: number | null }[]
  receipts: { id: number; receipt_no: string; registration_id: number; action: string; actor_id: number; day: number; detail: string }[]
}

export interface TxVerifyResult {
  found: boolean
  code?: string
  channel?: string
  doc?: TxDocument
  inbox_item?: TxInboxItem
  hash_ok?: boolean
  lifecycle?: string
  replaces_chain?: { doc_no: string; verify_code: string; status: string; issued_day: number }[]
  replaced_by?: { doc_no: string; verify_code: string; issued_day: number } | null
  message?: string
}
