"""Read ordered recipe LOTs from a versioned Train/Test snapshot."""

import re
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import file_digest
from math import isfinite
from os import fstat
from pathlib import Path

from pyarrow import parquet

from backend.adapters.dataset_sheet import DATASET_FILES
from backend.errors import WorkspaceError, missing_recipe
from pipelines.synthetic_cd import CD_COLUMN


LOT_SUFFIX = re.compile(r"^(.*?)(\d+)$")
LEGACY_VERSION = re.compile(r"[0-9a-f]{32}")


def existing_dataset_directory(directory: Path) -> Path:
    """Read old publication pointers so an interrupted legacy split stays isolated."""
    try:
        version = (directory / ".split-current").read_text(encoding="ascii").strip()
    except FileNotFoundError:
        return directory
    except UnicodeDecodeError as error:
        raise FileNotFoundError("Invalid legacy dataset pointer") from error
    archive = directory / ".split-versions"
    saved = archive / version
    if not LEGACY_VERSION.fullmatch(version) or archive.is_symlink() or saved.is_symlink() or not saved.is_dir():
        raise FileNotFoundError("Legacy dataset version is missing")
    return saved


def lot_order(lot_id: str | None) -> tuple[str, int, str]:
    if not isinstance(lot_id, str):
        return "", -1, ""
    if match := LOT_SUFFIX.fullmatch(lot_id):
        return match[1], int(match[2]), lot_id
    return lot_id, -1, lot_id


def file_revision(stream) -> tuple[int, int]:
    status = fstat(stream.fileno())
    return status.st_size, status.st_mtime_ns


def dataset_changed() -> WorkspaceError:
    return WorkspaceError(409, "dataset_changed", "데이터셋 버전이 바뀌었습니다. 다시 선택하세요.")


@dataclass(frozen=True)
class RecipeData:
    directory: Path
    test_directory: Path | None = None
    train_version: str | None = None
    test_version: str | None = None

    def path(self, split: str) -> Path:
        directory = self.test_directory if split == "test" and self.test_directory is not None else self.directory
        return directory / DATASET_FILES[split]

    def pinned_version(self, split: str) -> str | None:
        return self.train_version if split == "train" else self.test_version

    @contextmanager
    def source(self, split: str):
        with self.path(split).open("rb") as stream:
            revision = file_revision(stream)
            version = file_digest(stream, "sha256").hexdigest()
            if (expected := self.pinned_version(split)) and version != expected:
                raise dataset_changed()
            stream.seek(0)
            yield stream, version
            if file_revision(stream) != revision:
                raise dataset_changed()

    def version(self, split: str) -> str:
        if expected := self.pinned_version(split):
            return expected
        with self.source(split) as (_, version):
            return version

    @classmethod
    def snapshot(cls, directory: Path) -> "RecipeData":
        data = cls(directory)
        return cls(directory, train_version=data.version("train"), test_version=data.version("test"))

    def names(self, split: str) -> list[str]:
        with self.source(split) as (stream, _):
            return parquet.read_schema(stream).names

    def recipe_refs(self, split: str) -> list[dict]:
        with self.source(split) as (stream, version):
            table = parquet.read_table(stream, columns=["recipe_id"])
        return [
            {"recipe_id": recipe, "recipe_version": version}
            for recipe in sorted(set(table["recipe_id"].to_pylist()))
        ]

    def history(self, split: str, recipe_id: str, columns: list[str] | None = None) -> list[dict]:
        with self.source(split) as (stream, _):
            names = parquet.read_schema(stream).names
            if columns and not set(columns) <= set(names):
                raise ValueError("알 수 없는 파라미터가 포함되어 있습니다.")
            stream.seek(0)
            selection = ["lot_id", *columns] if columns is not None else names
            table = parquet.read_table(stream, columns=selection, filters=[("recipe_id", "=", recipe_id)])
        if not table.num_rows:
            raise missing_recipe()
        return sorted(table.to_pylist(), key=lambda row: lot_order(row["lot_id"]))

    def final_lots(self, split: str, recipe_ids: list[str], columns: list[str]) -> dict[str, dict]:
        if not recipe_ids:
            return {}
        with self.source(split) as (stream, _):
            table = parquet.read_table(
                stream, columns=["recipe_id", "lot_id", *columns], filters=[("recipe_id", "in", recipe_ids)],
            )
        return latest_lots(table)

    def targets(self, split: str) -> list[dict]:
        with self.source(split) as (stream, version):
            table = parquet.read_table(stream, columns=["recipe_id", "lot_id", CD_COLUMN])
        return [
            {"recipe_id": recipe, "recipe_version": version, "value": lot[CD_COLUMN], "lot_id": lot["lot_id"]}
            for recipe, lot in sorted(latest_lots(table).items())
            if isinstance(lot[CD_COLUMN], (int, float)) and isfinite(lot[CD_COLUMN])
        ]


def latest_lots(table) -> dict[str, dict]:
    return {
        row["recipe_id"]: row
        for row in sorted(table.to_pylist(), key=lambda row: lot_order(row["lot_id"]))
    }
