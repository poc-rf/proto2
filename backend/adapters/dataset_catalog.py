"""Resolve published dataset names and pin their Parquet versions for a comparison."""

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from backend.adapters.parquet import RecipeData
from backend.errors import WorkspaceError


DEFAULT_ID = "processed"


@dataclass(frozen=True)
class DatasetCatalog:
    processed: Path
    named: Path

    def directory(self, identifier: str) -> Path:
        if identifier == DEFAULT_ID:
            return self.processed
        if not identifier or identifier.startswith(".") or Path(identifier).name != identifier:
            raise WorkspaceError(404, "scenario_not_found", "등록된 데이터셋을 찾을 수 없습니다.")
        directory = self.named / identifier
        data = RecipeData(directory)
        if directory.is_symlink() or not all(
            data.path(split).is_file() and not data.path(split).is_symlink() for split in ("train", "test")
        ):
            raise WorkspaceError(404, "scenario_not_found", "등록된 데이터셋을 찾을 수 없습니다.")
        return directory

    def scope(self, identifier: str, directory: Path) -> dict:
        data = RecipeData(directory)
        version = sha256((data.version("train") + data.version("test")).encode()).hexdigest()
        return {"scenario_id": identifier, "scenario_version": version}

    def published(self):
        yield self.scope(DEFAULT_ID, self.processed), RecipeData(self.processed)
        if self.named.is_dir():
            for entry in sorted(self.named.iterdir()):
                if entry.name == DEFAULT_ID:
                    continue
                try:
                    directory = self.directory(entry.name)
                except WorkspaceError:
                    continue
                yield self.scope(entry.name, directory), RecipeData(directory)

    def resolve(self, selection: dict | None) -> tuple[RecipeData, dict]:
        directories = {}
        scopes = {}
        resolved = {}
        for split in ("train", "test"):
            selected = (selection or {}).get(split)
            identifier = selected["scenario_id"] if selected else DEFAULT_ID
            if identifier not in scopes:
                directories[identifier] = self.directory(identifier)
                scopes[identifier] = self.scope(identifier, directories[identifier])
            if selected and selected != scopes[identifier]:
                raise WorkspaceError(409, "dataset_changed", "데이터셋 버전이 바뀌었습니다. 다시 선택하세요.")
            resolved[split] = scopes[identifier]
        return RecipeData(directories[resolved["train"]["scenario_id"]], directories[resolved["test"]["scenario_id"]]), resolved
