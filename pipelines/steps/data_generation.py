"""Generate synthetic display photolithography recipe histories as MV-only CSV."""

import csv
import json
import re
from dataclasses import dataclass
from pathlib import Path
from random import Random
from typing import TextIO, Union

from pipelines.artifact_io import atomic_output_path
from pipelines.pipeline import Pipeline
from pipelines.synthetic_cd import exposure_groups

MV_CATALOG = Path(__file__).resolve().parents[2] / "docs/display-photolithography-parameters.json"
INITIAL_VARIATION_FRACTION = 0.04
TUNING_FIELDS_PER_CHANNEL = 3
DEFAULT_RAW_OUTPUT = Path("data/raw/generated.csv")


@dataclass(frozen=True)
class GenerationRequest:
    output: Union[Path, TextIO] = DEFAULT_RAW_OUTPUT
    recipes: int = 10
    lots_per_recipe: int = 4
    seed: int = 42


def validate_request(request: GenerationRequest) -> GenerationRequest:
    if request.recipes < 1:
        raise ValueError("recipes must be positive")
    if request.lots_per_recipe < 1:
        raise ValueError("lots per recipe must be positive")
    return request


def read_mv_columns() -> tuple[str, ...]:
    catalog = json.loads(MV_CATALOG.read_text(encoding="utf-8"))
    columns = tuple(name for family in catalog["families"] for name in family["field_ids"])
    if len(columns) != 2000 or any(
        not isinstance(name, str) or not re.fullmatch(r"mv_[a-z0-9]+(?:_[a-z0-9]+)+", name)
        for name in columns
    ) or len(set(columns)) != len(columns):
        raise ValueError("photolithography catalog must contain 2,000 unique MV field IDs")
    return columns


def write_recipe_history(request: GenerationRequest) -> int:
    mv_columns = read_mv_columns()
    if isinstance(request.output, Path):
        recipe_prefix = f"{request.output.stem}_recipe"
        with atomic_output_path(request.output) as temporary:
            with temporary.open("w", encoding="utf-8", newline="") as stream:
                return write_csv(request, stream, recipe_prefix, mv_columns)
    return write_csv(request, request.output, "recipe", mv_columns)


def write_csv(
    request: GenerationRequest,
    output: TextIO,
    recipe_prefix: str,
    mv_columns: tuple[str, ...],
) -> int:
    rng = Random(request.seed)
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(("recipe_id", "lot_id", *mv_columns))

    indices = {name: index for index, name in enumerate(mv_columns)}
    dose, focus = (
        tuple(indices[name] for name in group) for group in exposure_groups(mv_columns)
    )
    exposure = set(dose + focus)
    other_indices = [index for index in range(len(mv_columns)) if index not in exposure]
    variation_count = round(len(mv_columns) * INITIAL_VARIATION_FRACTION)
    baseline = [rng.uniform(0.30, 0.70) for _ in mv_columns]

    paired_fields = tuple(zip(dose, focus, strict=True))
    tuning_groups = [
        paired_fields[index:index + TUNING_FIELDS_PER_CHANNEL]
        for index in range(0, len(paired_fields), TUNING_FIELDS_PER_CHANNEL)
    ]
    for recipe_number in range(1, request.recipes + 1):
        recipe_id = f"{recipe_prefix}_{recipe_number:04d}"
        operating_point = baseline.copy()
        for index in rng.sample(other_indices, variation_count):
            operating_point[index] = rng.uniform(0.2, 0.8)
        for group, offset in ((dose, rng.uniform(-0.11, 0.19)), (focus, rng.uniform(-0.04, 0.08))):
            for index in group:
                operating_point[index] += offset

        fields = rng.choice(tuning_groups)
        tuned_indices = [index for pair in fields for index in pair]
        residual = rng.choice((-1, 1)) * rng.uniform(0.04, 0.10)
        settings = operating_point.copy()
        for lot_number in range(1, request.lots_per_recipe + 1):
            for index in tuned_indices:
                settings[index] = operating_point[index] + residual
            residual /= 2

            lot_id = f"{recipe_id}_lot_{lot_number:04d}"
            writer.writerow((recipe_id, lot_id, *(f"{value:.6f}" for value in settings)))

    return request.recipes * request.lots_per_recipe


data_generation = (
    Pipeline.start("validate_request", validate_request)
    .then("write_recipe_history", write_recipe_history)
)
