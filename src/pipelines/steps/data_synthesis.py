"""Append one synthetic CD observation per LOT to a serialized MV dataset."""

from dataclasses import dataclass
from hashlib import blake2b
from pathlib import Path
from random import Random

from pipelines.artifact_io import atomic_output_path
from pipelines.pipeline import Pipeline
from pipelines.steps.data_serialization import DEFAULT_OUTPUT as DEFAULT_MV_INPUT
from pipelines.synthetic_cd import CD_COLUMN, CD_MIN_NM, CD_MAX_NM, exposure_groups, linewidth_nm

DEFAULT_CV_OUTPUT = Path("data/processed/data_synthesis.parquet")
LOT_KEYS = ("recipe_id", "lot_id")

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
        collisions = sorted(name for name in names if name == CD_COLUMN or name.startswith("cv_"))
        if collisions:
            raise ValueError(f"input already contains observation columns: {collisions}")
        output_schema = pa.schema(
            [*input_schema, pa.field(CD_COLUMN, pa.float64())],
            metadata=input_schema.metadata,
        )
        for key in LOT_KEYS:
            if names.count(key) != 1 or not pa.types.is_string(input_schema.field(key).type):
                raise ValueError(f"input must contain one string column named {key!r}")

        groups = exposure_groups(names)
        exposure_columns = [name for group in groups for name in group]
        for name in exposure_columns:
            value_type = input_schema.field(name).type
            if not (pa.types.is_integer(value_type) or pa.types.is_floating(value_type)):
                raise ValueError(f"{name!r} must be numeric")

        columns = [*LOT_KEYS, *exposure_columns]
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
                        rows.append(synthesize_cd(row, key, groups, request.seed))
                    writer.write_batch(pa.RecordBatch.from_arrays(
                        [*batch.columns, pa.array(rows, type=pa.float64())], schema=output_schema
                    ))

    return CvSynthesisResult(request.output, len(seen))


def synthesize_cd(row, key, groups, seed):
    try:
        signal = linewidth_nm(row, groups)
    except ValueError as error:
        raise ValueError(f"{key!r}: {error}") from error
    # Seeding by LOT keeps synthetic observations reproducible even if rows reorder.
    lot_seed = blake2b(repr((seed, *key)).encode("utf-8"), digest_size=8).digest()
    rng = Random(lot_seed)
    return min(CD_MAX_NM, max(CD_MIN_NM, signal + rng.uniform(-0.08, 0.08)))


data_synthesis = (
    Pipeline.start("validate_request", validate_request)
    .then("write_cv_parquet", write_cv_parquet)
)
