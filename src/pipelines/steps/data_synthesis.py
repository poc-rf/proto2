"""Append normalized synthetic CV observations to a serialized MV dataset."""

from dataclasses import dataclass
from fnmatch import fnmatchcase
from hashlib import blake2b
from math import fsum, isfinite
from pathlib import Path
from random import Random

from pipelines.artifact_io import atomic_output_path
from pipelines.pipeline import Pipeline
from pipelines.steps.data_serialization import DEFAULT_OUTPUT as DEFAULT_MV_INPUT

DEFAULT_CV_OUTPUT = Path("data/processed/data_synthesis.parquet")
LOT_KEYS = ("recipe_id", "lot_id")

# Weights define a synthetic response over channel means, with no physical units.
CV_RESPONSES = {
    "cv_linewidth": {
        ("mv_expose_field_*_exposure_dose", "mv_expose_dose_*"): 0.7,
        ("mv_expose_field_*_focus_offset", "mv_expose_focus_offset_*"): 0.3,
    },
    "cv_overlay_error": {
        ("mv_align_correction_field_*_stage_x_correction", "mv_align_stage_x_offset_*"): 0.5,
        ("mv_align_correction_field_*_stage_y_correction", "mv_align_stage_y_offset_*"): 0.5,
    },
    "cv_resist_thickness": {
        ("mv_slit_coat_scan_*_coating_flow", "mv_coat_resist_flow_*"): 0.65,
        ("mv_slit_coat_scan_*_coating_gap", "mv_coat_slit_gap_*"): 0.35,
    },
}


@dataclass(frozen=True)
class CvSynthesisRequest:
    source: Path = DEFAULT_MV_INPUT
    output: Path = DEFAULT_CV_OUTPUT
    seed: int = 42


@dataclass(frozen=True)
class CvSynthesisResult:
    output: Path
    rows: int


def validate_request(request: CvSynthesisRequest) -> CvSynthesisRequest:
    if request.output.suffix.lower() != ".parquet":
        raise ValueError("output path must end in .parquet")
    if request.source.resolve() == request.output.resolve():
        raise ValueError("CV output must be separate from the MV input")
    return request


def write_cv_parquet(request: CvSynthesisRequest) -> CvSynthesisResult:
    try:
        import pyarrow as pa
        from pyarrow import parquet
    except ImportError as error:
        raise RuntimeError("install Parquet support with: python3 -m pip install -r requirements.txt") from error

    seen = set()
    with parquet.ParquetFile(request.source) as source:
        input_schema = source.schema_arrow
        names = input_schema.names
        collisions = sorted(set(names) & CV_RESPONSES.keys())
        if collisions:
            raise ValueError(f"input already contains synthetic CV columns: {collisions}")
        output_schema = pa.schema(
            [*input_schema, *(pa.field(name, pa.float64()) for name in CV_RESPONSES)],
            metadata=input_schema.metadata,
        )
        for key in LOT_KEYS:
            if names.count(key) != 1 or not pa.types.is_string(input_schema.field(key).type):
                raise ValueError(f"input must contain one string column named {key!r}")

        families = {}
        for weights in CV_RESPONSES.values():
            for patterns in weights:
                current, legacy = patterns
                families[patterns] = tuple(name for name in names if fnmatchcase(name, current)) or tuple(
                    name for name in names if fnmatchcase(name, legacy)
                )
        for patterns, columns in families.items():
            if not columns:
                current, legacy = patterns
                raise ValueError(f"input has no MV columns matching {current!r} or {legacy!r}")
            for name in columns:
                value_type = input_schema.field(name).type
                if not (pa.types.is_integer(value_type) or pa.types.is_floating(value_type)):
                    raise ValueError(f"{name!r} must be numeric")

        columns = list(LOT_KEYS) + [name for family in families.values() for name in family]
        with atomic_output_path(request.output) as temporary:
            with parquet.ParquetWriter(temporary, output_schema) as writer:
                for batch in source.iter_batches(batch_size=2048):
                    rows = []
                    for row in batch.select(columns).to_pylist():
                        key = tuple(row[name] for name in LOT_KEYS)
                        if not all(key):
                            raise ValueError("recipe_id and lot_id must be non-empty")
                        if key in seen:
                            raise ValueError(f"duplicate recipe_id/lot_id: {key!r}")
                        seen.add(key)
                        rows.append(synthesize_row(row, key, families, request.seed))
                    responses = [
                        pa.array((row[name] for row in rows), type=pa.float64())
                        for name in CV_RESPONSES
                    ]
                    writer.write_batch(pa.RecordBatch.from_arrays(
                        [*batch.columns, *responses], schema=output_schema
                    ))

    return CvSynthesisResult(request.output, len(seen))


def synthesize_row(row, key, families, seed):
    means = {}
    for patterns, columns in families.items():
        values = [row[name] for name in columns]
        if any(value is None or not isfinite(value) or not 0 <= value <= 1 for value in values):
            raise ValueError(f"{key!r}: {columns[0]!r} family values must be finite and in [0, 1]")
        means[patterns] = fsum(values) / len(values)

    # Seeding by LOT keeps synthetic observations reproducible even if rows reorder.
    lot_seed = blake2b(repr((seed, *key)).encode("utf-8"), digest_size=8).digest()
    rng = Random(lot_seed)
    result = {}
    for name, weights in CV_RESPONSES.items():
        signal = fsum(weight * means[patterns] for patterns, weight in weights.items())
        result[name] = min(1.0, max(0.0, signal + rng.uniform(-0.002, 0.002)))
    return result


data_synthesis = (
    Pipeline.start("validate_request", validate_request)
    .then("write_cv_parquet", write_cv_parquet)
)
