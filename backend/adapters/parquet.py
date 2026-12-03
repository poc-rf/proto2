"""Read recipe histories and value provenance from fixed Train and Test Parquet files."""

from dataclasses import dataclass
from hashlib import file_digest
from pathlib import Path

from pyarrow import parquet

from backend.adapters.dataset_sheet import DATASET_FILES
from backend.errors import missing_recipe
from src.pipelines.synthetic_cd import CD_COLUMN


@dataclass(frozen=True)
class RecipeData:
    directory: Path
    test_directory: Path | None = None

    def path(self, split: str) -> Path:
        directory = self.test_directory if split == "test" and self.test_directory is not None else self.directory
        return directory / DATASET_FILES[split]

    def version(self, split: str) -> str:
        with self.path(split).open("rb") as stream:
            return file_digest(stream, "sha256").hexdigest()

    def names(self, split: str) -> list[str]:
        return parquet.read_schema(self.path(split)).names

    def recipe_refs(self, split: str) -> list[dict]:
        table = parquet.read_table(self.path(split), columns=["recipe_id"])
        version = self.version(split)
        return [
            {"recipe_id": recipe, "recipe_version": version}
            for recipe in sorted(set(table["recipe_id"].to_pylist()))
        ]

    def history(self, split: str, recipe_id: str, columns: list[str] | None = None) -> list[dict]:
        names = self.names(split)
        if columns and not set(columns) <= set(names):
            raise ValueError("알 수 없는 파라미터가 포함되어 있습니다.")
        selection = ["lot_id", *columns] if columns is not None else names
        table = parquet.read_table(
            self.path(split), columns=selection, filters=[("recipe_id", "=", recipe_id)]
        )
        if not table.num_rows:
            raise missing_recipe()
        return table.sort_by("lot_id").to_pylist()

    def final_lots(self, split: str, recipe_ids: list[str], columns: list[str]) -> dict[str, dict]:
        if not recipe_ids:
            return {}
        table = parquet.read_table(
            self.path(split), columns=["recipe_id", "lot_id", *columns], filters=[("recipe_id", "in", recipe_ids)]
        )
        return {row["recipe_id"]: row for row in table.sort_by("lot_id").to_pylist()}

    def targets(self, split: str) -> list[dict]:
        table = parquet.read_table(self.path(split), columns=["recipe_id", "lot_id", CD_COLUMN])
        ordered = table.sort_by("lot_id")
        last_by_recipe = {}
        for recipe, lot, cv in zip(*(column.to_pylist() for column in ordered.columns)):
            if cv is not None:
                last_by_recipe[recipe] = (lot, cv)
        version = self.version(split)
        return [
            {"recipe_id": recipe, "recipe_version": version, "value": value, "lot_id": lot}
            for recipe, (lot, value) in sorted(last_by_recipe.items())
        ]
