"""Saved recommendation and validation results returned by FastAPI."""

from typing import Literal

from pydantic import BaseModel, Field

from backend.http.contracts import LotScore, StoredResponse

Verdict = Literal["pass", "fail", "not_evaluated"]
StageName = Literal["grounding", "physics_round_trip", "conformal"]


class ValidationCheck(StoredResponse):
    check_id: str
    status: Verdict
    message: str | None = None


class Coverage(BaseModel):
    covered: int
    total: int
    fraction: float | None = None


class ValidationStage(StoredResponse):
    status: Verdict
    checks: list[ValidationCheck] | None = None
    recomputed_cd_nm: str | None = None
    radius_nm: str | None = None
    interval_nm: list[str] | None = None
    coverage: Coverage | None = None


class Validation(StoredResponse):
    rule_version: str
    status: Verdict | None = None
    modules: dict[StageName, ValidationStage] | None = None
    checks: list[ValidationCheck] | None = None


class ComparisonValidation(BaseModel):
    comparison_id: str
    validation: Validation


class ParameterChange(BaseModel):
    parameter_key: str
    before: str
    after: str


class TargetAnalysis(BaseModel):
    absolute_error_nm: str
    target_nm: str
    predicted_nm: str
    tolerance_nm: str | None
    lower_nm: str | None
    upper_nm: str | None
    in_spec: bool | None


class EvaluatedMatches(BaseModel):
    status: Literal["evaluated"]
    changed: LotScore
    retained: LotScore
    excluded: int
    passed: bool | None = None


class PendingMatches(BaseModel):
    status: Literal["not_evaluated", "insufficient_history"]
    reason: str | None = None


class ProgressPoint(BaseModel):
    trial: int
    best_error_nm: str


class Progress(BaseModel):
    status: str
    start_error_nm: str | None
    recommended_error_nm: str | None
    tolerance_nm: str | None
    improvement_percent: float | None
    first_in_spec_trial: int | None
    points: list[ProgressPoint]


class Adjustments(BaseModel):
    status: str
    scope: str
    recommended_changes: int | None
    candidate_count: int
    feasible_count: int | None
    minimum_changes: int | None
    optimal_count: int | None


class ResultAnalysis(StoredResponse):
    target: TargetAnalysis
    lot4_matches: EvaluatedMatches | PendingMatches
    progress: Progress | None = None
    adjustments: Adjustments | None = None


class RecommendationReport(StoredResponse):
    comparison_id: str
    conversation_id: str
    comparison_request_id: str
    updated_at: str
    cv_unit: Literal["normalized", "nm"]
    recipe_id: str
    question_text: str | None = None
    prediction_source_ref: str
    group_conditions: dict[str, str]
    changes: list[ParameterChange]
    predicted_cd_nm: str
    target_cd_nm: str
    tolerance_nm: str | None
    validation: Validation
    result_analysis: ResultAnalysis


class VerdictCounts(BaseModel):
    pass_: int = Field(alias="pass")
    fail: int
    not_evaluated: int


class ValidationSummary(BaseModel):
    total: int
    status_counts: VerdictCounts
    modules: dict[StageName, VerdictCounts]
    recent: list[RecommendationReport]
    batch: None
