"""Partition a synthesized dataset without splitting any recipe across outputs."""

import os
from dataclasses import dataclass
from math import ceil
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from typing import Tuple

from pipelines.pipeline import Pipeline
from pipelines.steps.data_synthesis import DEFAULT_CV_OUTPUT

TRAIN_FILENAME = "data_train.parquet"
TEST_FILENAME = "data_test.parquet"
DEFAULT_TEST_FRACTION = 0.2
DEFAULT_SEED = 42


@dataclass(frozen=True)
class DatasetSplitRequest:
    source: Path = DEFAULT_CV_OUTPUT
    output_directory: Path = DEFAULT_CV_OUTPUT.parent
    test_fraction: float = DEFAULT_TEST_FRACTION
    seed: int = DEFAULT_SEED


@dataclass(frozen=True)
class DatasetPartition:
    path: Path
    recipes: int
    rows: int


@dataclass(frozen=True)
class DatasetSplitResult:
    train: DatasetPartition
    test: DatasetPartition


def validate_request(request: DatasetSplitRequest) -> DatasetSplitRequest:
    if not 0 < request.test_fraction < 1:
        raise ValueError("test fraction must be greater than 0 and less than 1")
    for name in (TRAIN_FILENAME, TEST_FILENAME):
        output = request.output_directory / name
        if output.resolve() == request.source.resolve():
            raise ValueError("split outputs must be separate from the source dataset")
        if output.is_symlink() or (output.exists() and not output.is_file()):
            raise ValueError(f"output must be a regular file: {output}")
    return request


def publish_split(staging: Path, outputs: Tuple[Path, Path]) -> None:
    backups = {}
    for index, output in enumerate(outputs):
        if output.exists():
            backup = staging / f".previous-{index}"
            os.link(output, backup)
            backups[output] = backup

    published = []
    try:
        for output in outputs:
            (staging / output.name).replace(output)
            published.append(output)
    except OSError:
        for output in reversed(published):
            if output in backups:
                backups[output].replace(output)
            else:
                output.unlink()
        raise


def split_dataset(request: DatasetSplitRequest) -> DatasetSplitResult:
    try:
        import pyarrow as pa
        from pyarrow import compute, parquet
    except ImportError as error:
        raise RuntimeError("install Parquet support with: python3 -m pip install -r requirements.txt") from error

    train_path = request.output_directory / TRAIN_FILENAME
    test_path = request.output_directory / TEST_FILENAME
    train_rows = test_rows = 0

    with parquet.ParquetFile(request.source) as source:
        schema = source.schema_arrow
        recipe_index = schema.get_field_index("recipe_id")
        if recipe_index < 0 or not pa.types.is_string(schema.field(recipe_index).type):
            raise ValueError("input must contain one string column named 'recipe_id'")

        recipe_ids = set()
        for batch in source.iter_batches(columns=["recipe_id"]):
            values = batch.column(0).to_pylist()
            if any(value is None or not value.strip() for value in values):
                raise ValueError("recipe_id must be non-empty")
            recipe_ids.update(values)

        if len(recipe_ids) < 2:
            raise ValueError("at least two distinct recipe IDs are required")

        recipes = sorted(recipe_ids)
        Random(request.seed).shuffle(recipes)
        test_count = min(len(recipes) - 1, ceil(len(recipes) * request.test_fraction))
        test_recipes = pa.array(recipes[:test_count], type=pa.string())

        request.output_directory.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=request.output_directory, prefix=".data-split-") as directory:
            staging = Path(directory)
            with parquet.ParquetWriter(staging / train_path.name, schema) as train_writer:
                with parquet.ParquetWriter(staging / test_path.name, schema) as test_writer:
                    for batch in source.iter_batches(batch_size=2048):
                        is_test = compute.is_in(batch.column(recipe_index), value_set=test_recipes)
                        train_batch = batch.filter(compute.invert(is_test))
                        test_batch = batch.filter(is_test)
                        if train_batch.num_rows:
                            train_writer.write_batch(train_batch)
                            train_rows += train_batch.num_rows
                        if test_batch.num_rows:
                            test_writer.write_batch(test_batch)
                            test_rows += test_batch.num_rows
            publish_split(staging, (train_path, test_path))

    return DatasetSplitResult(
        train=DatasetPartition(train_path, len(recipes) - test_count, train_rows),
        test=DatasetPartition(test_path, test_count, test_rows),
    )


data_split = (
    Pipeline.start("validate_request", validate_request)
    .then("split_dataset", split_dataset)
)
