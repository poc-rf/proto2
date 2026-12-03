import type { LotScore } from "../evaluation/types";

export type Verdict = "pass" | "fail" | "not_evaluated";
export type StageId = "grounding" | "physics_round_trip" | "conformal";

export interface Check {
  check_id: string;
  status: Verdict;
  message?: string;
  criterion?: string | null;
  observed?: string | null;
}
export interface ValidationStage {
  status: Verdict;
  rule_version?: string;
  checks?: Check[];
  observation_source?: string;
  recomputed_cd_nm?: string | null;
  radius_nm?: string | null;
  interval_nm?: string[] | null;
  coverage?: { covered: number; total: number } | null;
  calibration_count?: number;
  holdout_count?: number;
  target_relation?: "contained" | "overlap" | "disjoint";
}
export interface ParameterChange {
  parameter_key: string;
  before: string;
  after: string;
}
export interface TargetAnalysis {
  absolute_error_nm: string;
  target_nm: string;
  predicted_nm: string;
  tolerance_nm: string | null;
  lower_nm: string | null;
  upper_nm: string | null;
  in_spec: boolean | null;
}
export interface Adjustments {
  status: string;
  recommended_changes: number | null;
  scope: string;
  candidate_count: number;
  feasible_count: number | null;
  minimum_changes: number | null;
  optimal_count: number | null;
}
export type LotMatches =
  | { status: "evaluated"; changed: LotScore; retained: LotScore; excluded: number; passed?: boolean | null }
  | { status: "not_evaluated" | "insufficient_history"; reason?: string };
export interface ProgressPoint {
  trial: number;
  best_error_nm: string;
}
export interface Progress {
  status: string;
  improvement_percent: number | null;
  start_error_nm: string | null;
  recommended_error_nm: string | null;
  tolerance_nm: string | null;
  first_in_spec_trial: number | null;
  points: ProgressPoint[];
}
export interface MoveEvidence {
  status: string;
  steps: {
    trial: number;
    parent_trial: number;
    event_count: number;
    opportunities: number;
    move: ParameterChange[];
  }[];
}
export interface RecommendationReport {
  cv_unit?: "normalized" | "nm";
  recipe_id: string;
  comparison_id: string;
  conversation_id: string;
  comparison_request_id: string;
  updated_at: string;
  group_conditions: Record<string, string>;
  predicted_cd_nm: string;
  target_cd_nm: string;
  tolerance_nm: string | null;
  question_text?: string | null;
  prediction_source_ref: string;
  validation?: {
    rule_version: string;
    modules?: Partial<Record<StageId, ValidationStage>>;
    checks?: Check[];
  } | null;
  changes?: ParameterChange[] | null;
  result_analysis?: {
    target?: TargetAnalysis;
    adjustments?: Adjustments;
    lot4_matches?: LotMatches;
    progress?: Progress;
    move_evidence?: MoveEvidence;
    unavailable_reason?: string;
  };
}
