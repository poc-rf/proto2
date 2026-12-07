"""Expose catalog and recipe-scoped sheet views of the fixed Train and Test files."""

from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Path as PathParam, Query, Response
from pyarrow import ArrowException

from backend.adapters.dataset_sheet import DATASET_FILES, DatasetCatalog, DatasetSheet, read_catalog, read_sheet
from backend.adapters.parquet import existing_dataset_directory
from backend.errors import WorkspaceError
from backend.http.errors import error_responses

Split = Annotated[str, PathParam(json_schema_extra={"enum": ["train", "test"]})]


def routes(directory: Path) -> APIRouter:
    router = APIRouter(prefix="/api/datasets", tags=["Datasets"], responses=error_responses(404, 422))

    def dataset_path(split: str, response: Response) -> Path:
        filename = DATASET_FILES.get(split)
        if filename is None:
            raise WorkspaceError(404, "dataset_not_found", "Train 또는 Test를 선택하세요.")
        response.headers["Cache-Control"] = "no-store"
        return directory / filename

    @router.get("/{split}/catalog", summary="List parameters and recipes in the fixed Train or Test dataset")
    def catalog(split: Split, response: Response) -> DatasetCatalog:
        path = dataset_path(split, response)
        try:
            return read_catalog(existing_dataset_directory(path.parent) / path.name)
        except FileNotFoundError as error:
            raise WorkspaceError(404, "artifact_missing", f"{path.name} 파일이 없습니다.") from error
        except (ArrowException, OSError, ValueError) as error:
            raise WorkspaceError(422, "invalid_dataset", f"{path.name} 데이터셋을 읽을 수 없습니다.") from error

    @router.get("/{split}", summary="Read a recipe sheet from the fixed Train or Test dataset")
    def dataset(
        split: Split, response: Response,
        recipe_id: Annotated[str | None, Query(min_length=1)] = None,
    ) -> DatasetSheet:
        path = dataset_path(split, response)
        try:
            result = read_sheet(existing_dataset_directory(path.parent) / path.name, recipe_id)
        except FileNotFoundError as error:
            raise WorkspaceError(404, "artifact_missing", f"{path.name} 파일이 없습니다.") from error
        except (ArrowException, OSError, ValueError) as error:
            raise WorkspaceError(422, "invalid_dataset", f"{path.name} 데이터셋을 읽을 수 없습니다.") from error
        if recipe_id is not None and not result.lots:
            raise WorkspaceError(404, "recipe_not_found", "선택한 데이터셋에 레시피가 없습니다.")
        return result

    return router
