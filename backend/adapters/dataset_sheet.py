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


@dataclass(frozen=True)
class DatasetCatalog:
    parameters: list[str]
    recipes: list[str]


def parameter_names(names: list[str]) -> list[str]:
    if len(names) != len(set(names)) or any(key not in names for key in LOT_KEYS):
        raise ValueError("expected unique columns including recipe_id and lot_id")
    return [name for name in names if name not in LOT_KEYS]


def identifiers(table, key: str) -> list[str]:
    values = table[key].to_pylist()
    if any(not isinstance(value, str) or not value.strip() for value in values):
        raise ValueError(f"{key} must contain non-empty strings")
    return values


def read_catalog(path: Path) -> DatasetCatalog:
    from pyarrow import parquet

    with parquet.ParquetFile(path) as source:
        parameters = parameter_names(source.schema_arrow.names)
        recipes = identifiers(source.read(columns=["recipe_id"]), "recipe_id")
    return DatasetCatalog(parameters, sorted(set(recipes)))


def read_sheet(path: Path, recipe_id: str | None = None) -> DatasetSheet:
    from pyarrow import parquet

    if recipe_id is None:
        with parquet.ParquetFile(path) as source:
            table = source.read()
    else:
        with path.open("rb") as stream:
            table = parquet.read_table(stream, filters=[("recipe_id", "=", recipe_id)])

    parameters = parameter_names(table.column_names)
    recipes, lot_ids = (identifiers(table, key) for key in LOT_KEYS)
    lots = [Lot(recipe, lot) for recipe, lot in zip(recipes, lot_ids, strict=True)]
    rows = [
        [name, *(None if value is None else str(value) for value in table[name].to_pylist())]
        for name in parameters
    ]
    return DatasetSheet(path.name, len(set(recipes)), lots, rows)
