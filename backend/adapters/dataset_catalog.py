"""Resolve published dataset names and pin their Parquet versions for a comparison."""

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from backend.adapters.parquet import LEGACY_VERSION, RecipeData, dataset_changed, existing_dataset_directory
from backend.errors import WorkspaceError


DEFAULT_ID = "processed"


@dataclass(frozen=True)
class DatasetCatalog:
    processed: Path
    named: Path

    def directory(self, identifier: str) -> Path:
        if not identifier or identifier.startswith(".") or Path(identifier).name != identifier:
            raise WorkspaceError(404, "scenario_not_found", "등록된 데이터셋을 찾을 수 없습니다.")
        directory = self.processed if identifier == DEFAULT_ID else self.named / identifier
        if identifier != DEFAULT_ID and directory.is_symlink():
            raise WorkspaceError(404, "scenario_not_found", "등록된 데이터셋을 찾을 수 없습니다.")
        return directory

    def snapshot(self, identifier: str) -> RecipeData:
        directory = self.directory(identifier)
        try:
            data = RecipeData(existing_dataset_directory(directory))
            files = (data.path(split) for split in ("train", "test"))
            if not all(path.is_file() and (identifier == DEFAULT_ID or not path.is_symlink()) for path in files):
                raise FileNotFoundError(directory)
            return RecipeData.snapshot(data.directory)
        except FileNotFoundError as error:
            raise WorkspaceError(404, "scenario_not_found", "등록된 데이터셋을 찾을 수 없습니다.") from error

    @staticmethod
    def versioned_scope(identifier: str, data: RecipeData) -> dict:
        version = sha256((data.train_version + data.test_version).encode()).hexdigest()
        return {"scenario_id": identifier, "scenario_version": version}

    def selected_snapshot(self, selection: dict) -> RecipeData:
        identifier = selection["scenario_id"]
        data = self.snapshot(identifier)
        if selection != self.versioned_scope(identifier, data):
            raise dataset_changed()
        return data

    def original_train(self, selection: dict | None, version: str) -> RecipeData:
        identifier = selection["scenario_id"] if selection else DEFAULT_ID
        directory = self.directory(identifier)
        candidates = [directory]
        # Earlier versions preserved overwritten originals here.
        archive = directory / ".split-versions"
        if archive.is_dir() and not archive.is_symlink():
            candidates.extend(
                entry for entry in archive.iterdir()
                if LEGACY_VERSION.fullmatch(entry.name) and entry.is_dir() and not entry.is_symlink()
            )
        for candidate in candidates:
            data = RecipeData(candidate)
            path = data.path("train")
            if path.is_symlink() and candidate != self.processed:
                continue
            try:
                if data.version("train") == version:
                    return RecipeData(candidate, train_version=version)
            except FileNotFoundError:
                continue
        raise WorkspaceError(409, "dataset_changed", "비교에 사용한 Train 원본 버전을 찾을 수 없습니다.")

    def published(self):
        candidates = [DEFAULT_ID]
        if self.named.is_dir():
            candidates.extend(entry.name for entry in sorted(self.named.iterdir()) if entry.name != DEFAULT_ID)
        for identifier in candidates:
            try:
                data = self.snapshot(identifier)
            except WorkspaceError as error:
                if error.code != "scenario_not_found":
                    raise
                continue
            yield self.versioned_scope(identifier, data), data

    def resolve(self, selection: dict | None) -> tuple[RecipeData, dict]:
        snapshots = {}
        scopes = {}
        resolved = {}
        for split in ("train", "test"):
            selected = (selection or {}).get(split)
            identifier = selected["scenario_id"] if selected else DEFAULT_ID
            if identifier not in snapshots:
                data = self.snapshot(identifier)
                snapshots[identifier] = data
                scopes[identifier] = self.versioned_scope(identifier, data)
            if selected and selected != scopes[identifier]:
                raise dataset_changed()
            resolved[split] = scopes[identifier]
        train = snapshots[resolved["train"]["scenario_id"]]
        test = snapshots[resolved["test"]["scenario_id"]]
        return RecipeData(train.directory, test.directory, train.train_version, test.test_version), resolved
