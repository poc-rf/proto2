"""Read the two pipeline artifacts and project them into the evaluation sheet."""

from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

DATASET_FILES = {
    "train": "data_train.parquet",
    "test": "data_test.parquet",
}
LOT_KEYS = ("recipe_id", "lot_id")


@dataclass(frozen=True)
class Lot:
    recipe_id: str
    lot_id: str


@dataclass(frozen=True)
class DatasetSheet:
    filename: str
    recipe_count: int
    lots: List[Lot]
    rows: List[List[Optional[str]]]


def read_sheet(path: Path) -> DatasetSheet:
    from pyarrow import parquet

    with parquet.ParquetFile(path) as source:
        table = source.read()
    names = table.column_names
    if len(names) != len(set(names)) or any(key not in names for key in LOT_KEYS):
        raise ValueError("expected unique columns including recipe_id and lot_id")

    key_columns = [table[key].to_pylist() for key in LOT_KEYS]
    if any(not isinstance(value, str) or not value.strip() for column in key_columns for value in column):
        raise ValueError("recipe_id and lot_id must contain non-empty strings")

    lots = [Lot(recipe_id, lot_id) for recipe_id, lot_id in zip(*key_columns)]
    rows = [
        [name, *(None if value is None else str(value) for value in table[name].to_pylist())]
        for name in names
        if name not in LOT_KEYS
    ]
    return DatasetSheet(path.name, len(set(key_columns[0])), lots, rows)
