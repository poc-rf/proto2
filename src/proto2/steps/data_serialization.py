"""Combine compatible CSV files under one raw directory into a Parquet file."""

import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Tuple

from proto2.pipeline import Pipeline

if TYPE_CHECKING:
    from pyarrow import Table


DEFAULT_OUTPUT = Path("data/processed/data.parquet")


@dataclass(frozen=True)
class SerializationRequest:
    raw_directory: Path
    output: Path = DEFAULT_OUTPUT


@dataclass(frozen=True)
class CsvInputs:
    files: Tuple[Path, ...]
    output: Path


@dataclass(frozen=True)
class SerializedData:
    output: Path
    files: int
    rows: int


def discover_csvs(request: SerializationRequest) -> CsvInputs:
    if not request.raw_directory.is_dir():
        raise ValueError(f"raw directory does not exist: {request.raw_directory}")
    if request.output.suffix.lower() != ".parquet":
        raise ValueError("output path must end in .parquet")

    files = tuple(sorted(
        path for path in request.raw_directory.rglob("*")
        if path.suffix.lower() == ".csv" and not path.is_symlink() and path.is_file()
    ))
    if not files:
        raise ValueError(f"no CSV files found under {request.raw_directory}")
    return CsvInputs(files, request.output)


def read_csv(path: Path) -> "Table":
    import pyarrow as pa
    from pyarrow import csv

    try:
        table = csv.read_csv(
            path,
            parse_options=csv.ParseOptions(newlines_in_values=True),
            convert_options=csv.ConvertOptions(
                column_types={"recipe_id": pa.string(), "lot_id": pa.string()}
            ),
        )
    except (OSError, pa.ArrowException) as error:
        raise ValueError(f"{path}: {error}") from error

    names = table.column_names
    if not all(names) or len(set(names)) != len(names):
        raise ValueError(f"{path}: column names must be non-empty and unique")
    return table


def write_parquet(inputs: CsvInputs) -> SerializedData:
    try:
        import pyarrow as pa
        from pyarrow import parquet
    except ImportError as error:
        raise RuntimeError("install Parquet support with: python3 -m pip install -r requirements.txt") from error

    first, *rest = inputs.files
    schema = read_csv(first).schema
    expected = set(schema.names)
    for path in rest:
        incoming = read_csv(path).schema
        actual = set(incoming.names)
        if actual != expected:
            raise ValueError(
                f"{path}: columns differ from {first} "
                f"(missing: {sorted(expected - actual)}, extra: {sorted(actual - expected)})"
            )
        try:
            schema = pa.unify_schemas([schema, incoming], promote_options="permissive")
        except pa.ArrowException as error:
            raise ValueError(f"{path}: incompatible column types: {error}") from error

    inputs.output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=inputs.output.parent, suffix=".tmp", delete=False) as stream:
        temporary = Path(stream.name)
    rows = 0
    try:
        with parquet.ParquetWriter(temporary, schema) as writer:
            for path in inputs.files:
                table = read_csv(path)
                try:
                    writer.write_table(table.select(schema.names).cast(schema))
                except (KeyError, pa.ArrowException) as error:
                    raise ValueError(f"{path}: cannot write rows: {error}") from error
                rows += table.num_rows
        temporary.replace(inputs.output)
    finally:
        temporary.unlink(missing_ok=True)
    return SerializedData(inputs.output, len(inputs.files), rows)


data_serialization = (
    Pipeline.start("discover_csvs", discover_csvs)
    .then("write_parquet", write_parquet)
)
