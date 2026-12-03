"""Generate synthetic display photolithography recipe histories as MV-only CSV."""

import csv
from dataclasses import dataclass
from pathlib import Path
from random import Random
from typing import TextIO, Union

from pipelines.artifact_io import atomic_output_path
from pipelines.pipeline import Pipeline

# Each family has 50 virtual channels. Values are normalized synthetic settings.
MV_FAMILIES = (
    ("clean", ("spray_pressure", "rinse_flow", "brush_speed", "air_flow", "dwell_time")),
    ("coat", ("resist_flow", "slit_gap", "scan_speed", "pump_speed", "dispense_time")),
    ("soft_bake", ("plate_temperature", "heater_power", "exhaust_flow", "dwell_time", "gap")),
    ("align", ("stage_x_offset", "stage_y_offset", "stage_rotation", "scan_speed", "settle_time")),
    ("expose", ("dose", "focus_offset", "scan_speed", "shutter_time", "lamp_power")),
    ("post_exposure_bake", ("plate_temperature", "heater_power", "exhaust_flow", "dwell_time", "gap")),
    ("develop", ("developer_flow", "spray_pressure", "nozzle_speed", "dwell_time", "bath_temperature")),
    ("rinse_dry", ("rinse_flow", "air_pressure", "air_temperature", "scan_speed", "dwell_time")),
)

MV_COLUMNS = tuple(
    f"mv_{stage}_{family}_{channel:02d}"
    for stage, families in MV_FAMILIES
    for family in families
    for channel in range(1, 51)
)
TUNED_MVS_PER_RECIPE = 12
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


def write_recipe_history(request: GenerationRequest) -> int:
    if isinstance(request.output, Path):
        recipe_prefix = f"{request.output.stem}_recipe"
        with atomic_output_path(request.output) as temporary:
            with temporary.open("w", encoding="utf-8", newline="") as stream:
                return write_csv(request, stream, recipe_prefix)
    return write_csv(request, request.output, "recipe")


def write_csv(request: GenerationRequest, output: TextIO, recipe_prefix: str) -> int:
    rng = Random(request.seed)
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(("recipe_id", "lot_id", *MV_COLUMNS))

    for recipe_number in range(1, request.recipes + 1):
        recipe_id = f"{recipe_prefix}_{recipe_number:04d}"
        settings = [rng.uniform(0.2, 0.8) for _ in MV_COLUMNS]
        tuned_indices = rng.sample(range(len(MV_COLUMNS)), TUNED_MVS_PER_RECIPE)
        responses = [(index, rng.choice((-1, 1))) for index in tuned_indices]
        residual = rng.choice((-1, 1)) * rng.uniform(0.08, 0.20)

        for lot_number in range(1, request.lots_per_recipe + 1):
            if lot_number > 1:
                # In this local response model, each adjustment closes half the prior gap.
                correction = residual / (2 * len(responses))
                for index, direction in responses:
                    settings[index] -= direction * correction
                residual /= 2

            lot_id = f"{recipe_id}_lot_{lot_number:04d}"
            writer.writerow((recipe_id, lot_id, *(f"{value:.6f}" for value in settings)))

    return request.recipes * request.lots_per_recipe


data_generation = (
    Pipeline.start("validate_request", validate_request)
    .then("write_recipe_history", write_recipe_history)
)
