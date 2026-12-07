"""Synthetic CD response shared by the LOT generator and the recommendation model."""

from fnmatch import fnmatchcase
from math import fsum, isfinite
from statistics import mean

CD_COLUMN = "cd_nm"
CD_MIN_NM = 20.0
CD_MAX_NM = 60.0
CD_SPAN_NM = CD_MAX_NM - CD_MIN_NM
EXPOSURE_WEIGHTS = (0.7, 0.3)
EXPOSURE_PATTERNS = (
    ("mv_expose_field_*_exposure_dose", "mv_expose_dose_*"),
    ("mv_expose_field_*_focus_offset", "mv_expose_focus_offset_*"),
)


def exposure_groups(names) -> tuple[tuple[str, ...], ...]:
    names = sorted(names)
    groups = []
    for current, legacy in EXPOSURE_PATTERNS:
        columns = tuple(name for name in names if fnmatchcase(name, current)) or tuple(
            name for name in names if fnmatchcase(name, legacy)
        )
        if not columns:
            raise ValueError(f"input has no MV columns matching {current!r} or {legacy!r}")
        groups.append(columns)
    return tuple(groups)


def cd_change_nm(changes: tuple[float, ...]) -> float:
    return CD_SPAN_NM * fsum(weight * value for weight, value in zip(EXPOSURE_WEIGHTS, changes, strict=True))


def linewidth_nm(values: dict, groups: tuple[tuple[str, ...], ...]) -> float:
    means = []
    for names in groups:
        group = [values[name] for name in names]
        if any(type(value) not in (int, float) or not isfinite(value) or not 0 <= value <= 1 for value in group):
            raise ValueError(f"{names[0]!r} family values must be finite and in [0, 1]")
        means.append(mean(group))
    return CD_MIN_NM + cd_change_nm(tuple(means))
