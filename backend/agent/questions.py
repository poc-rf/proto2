"""Interpret pending numeric questions, including old mislabeled tolerance questions."""

import re
from dataclasses import dataclass
from typing import Literal

from backend.errors import WorkspaceError
from pipelines.synthetic_cd import CD_MAX_NM, CD_MIN_NM, CD_SPAN_NM


QuestionField = Literal["target", "tolerance"]
TOLERANCE_PROMPT = re.compile(r"공차|허용\s*오차|\btolerance\b", re.IGNORECASE)


@dataclass(frozen=True)
class RecommendationQuestion:
    field: QuestionField
    target: float | None = None
    tolerance: float | None = None

    @property
    def prompt(self) -> str:
        if self.field == "tolerance":
            return f"목표 합성 CD {self.target:.8g} nm의 공차를 nm 단위로 입력해 주세요."
        return "목표 합성 CD를 nm 단위로 입력해 주세요."


def pending_field(conversation: dict) -> QuestionField:
    if (conversation.get("question") or {}).get("field") == "tolerance":
        return "tolerance"
    if TOLERANCE_PROMPT.search(conversation.get("message") or ""):
        return "tolerance"
    return "target"


def read_answer(field: QuestionField, raw: object) -> tuple[float, str]:
    try:
        value = float(raw) if isinstance(raw, (str, int, float)) and not isinstance(raw, bool) else float("nan")
    except (OverflowError, ValueError):
        value = float("nan")

    if field == "tolerance":
        if not 0 <= value <= CD_SPAN_NM:
            raise WorkspaceError(422, "tolerance_invalid", f"0~{CD_SPAN_NM:g} nm 범위의 공차를 입력하세요.", field="value")
        return value, f"공차는 ±{value:.8g} nm입니다."
    if not CD_MIN_NM <= value <= CD_MAX_NM:
        raise WorkspaceError(422, "goal_invalid", f"{CD_MIN_NM:g}~{CD_MAX_NM:g} nm 범위의 합성 CD를 입력하세요.", field="value")
    return value, f"목표 합성 CD는 {value:.8g} nm입니다."
