"""Read recommendation conditions from user input, independently of model arguments."""

import re
from dataclasses import dataclass, field

from pipelines.synthetic_cd import CD_MAX_NM, CD_MIN_NM, CD_SPAN_NM


NUMBER = r"[+-]?(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][+-]?\d+)?(?!\d|[.,]\d)"
UNIT = r"(?:(?!and\b|or\b|please\b|for\b|with\b|instead\b|rather\b|but\b)[a-zµμå]+(?![a-zµμå])|%|나노미터|피코미터|마이크로미터|밀리미터|옹스트롬)"
MEASURE = rf"(?P<value>{NUMBER})(?:\s*(?P<unit>{UNIT}))?"
NEXT_MEASURE = re.compile(MEASURE, re.IGNORECASE)
NM_PER_UNIT = {
    "nm": 1, "나노미터": 1, "pm": 0.001, "피코미터": 0.001,
    "um": 1_000, "µm": 1_000, "μm": 1_000, "마이크로미터": 1_000,
    "mm": 1_000_000, "밀리미터": 1_000_000, "å": 0.1, "옹스트롬": 0.1,
}
TARGET_LABEL = r"(?:목표(?:\s*(?:합성\s*)?(?:CD|선폭))?|(?:합성\s*)?CD|target(?:\s+CD)?)"
TOLERANCE_LABEL = r"(?:공차|허용\s*오차|tolerance)"
ASSIGN = r"\s*(?:[:=]|은|는|값은|이|가|of)?\s*"
BOUND = r"(?:(?P<bound>[<>≤≥~≈]=?|(?:greater|less|more|fewer)\s+than\b|at\s+(?:least|most)\b|(?:최대|최소|약)(?=\s|\d))\s*)?"
TARGET = re.compile(TARGET_LABEL + ASSIGN + BOUND + MEASURE, re.IGNORECASE)
TARGET_BEFORE = re.compile(rf"(?P<value>{NUMBER})\s*(?P<unit>{UNIT})\s*(?:의\s*)?(?:목표|target)", re.IGNORECASE)
TOLERANCE = re.compile(TOLERANCE_LABEL + ASSIGN + BOUND + r"(?:±|\+/-)?\s*" + MEASURE, re.IGNORECASE)
PLUS_MINUS = re.compile(r"(?:±|\+/-)\s*" + MEASURE, re.IGNORECASE)
CORRECTION = re.compile(r"\s*(?:말고|대신|아니고|에서)\s*", re.IGNORECASE)
ALTERNATIVE = re.compile(r"\s*(?:또는|혹은|이나|나|이랑|랑|와|과|및|or\b|and\b|to\b|[,~–—/-])\s*", re.IGNORECASE)
RANGE_END = re.compile(
    r"\s*(?:사이|범위|이상|이하|초과|미만|보다|내외|쯤|or\s+(?:higher|lower|more|less)\b)",
    re.IGNORECASE,
)
REUSE = re.compile(r"(?:이전|직전|방금)\s*(?:추천의\s*)?조건(?:을|은)?\s*그대로|같은\s*조건으로", re.IGNORECASE)


def nanometers(match: re.Match[str], inherited_unit: str = "nm") -> float | None:
    factor = NM_PER_UNIT.get((match["unit"] or inherited_unit).lower())
    return None if factor is None else float(match["value"]) * factor


def matching_value(text: str, patterns: tuple[re.Pattern[str], ...], low: float, high: float) -> tuple[float | None, bool]:
    values = set()
    consumed = []
    for pattern in patterns:
        for match in pattern.finditer(text):
            start = match.start()
            if any(left <= start < right for left, right in consumed):
                continue
            inherited_unit = "nm"
            bounded = bool(match.groupdict().get("bound"))
            while correction := CORRECTION.match(text, match.end()):
                inherited_unit = match["unit"] or inherited_unit
                corrected = NEXT_MEASURE.match(text, correction.end())
                if corrected is None:
                    return None, True
                match = corrected
                bounded = False
            if alternative := ALTERNATIVE.match(text, match.end()):
                if NEXT_MEASURE.match(text, alternative.end()):
                    return None, True
            if bounded or RANGE_END.match(text, match.end()):
                return None, True
            consumed.append((start, match.end()))
            value = nanometers(match, inherited_unit)
            if value is None or not low <= value <= high:
                return None, True
            values.add(value)
    if len(values) != 1:
        return None, bool(values)
    return values.pop(), True


@dataclass(frozen=True)
class RecommendationConditions:
    target: float | None = None
    tolerance: float | None = None
    mentioned: frozenset[str] = field(default_factory=frozenset)

    @classmethod
    def from_text(cls, text: str) -> "RecommendationConditions":
        target, target_mentioned = matching_value(text, (TARGET, TARGET_BEFORE), CD_MIN_NM, CD_MAX_NM)
        tolerance, tolerance_mentioned = matching_value(text, (TOLERANCE, PLUS_MINUS), 0, CD_SPAN_NM)
        mentioned = frozenset(
            name for name, present in (("target", target_mentioned), ("tolerance", tolerance_mentioned)) if present
        )
        return cls(target, tolerance, mentioned)

    def with_known(self, known: dict) -> "RecommendationConditions":
        return RecommendationConditions(
            self.target if "target" in self.mentioned else known.get("target"),
            self.tolerance if "tolerance" in self.mentioned else known.get("tolerance"),
            self.mentioned,
        )
