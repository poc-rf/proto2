"""Expose catalog and recipe-scoped sheet views of the fixed Train and Test files."""

from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Response
from pyarrow import ArrowException

from backend.adapters.dataset_sheet import DATASET_FILES, DatasetCatalog, DatasetSheet, read_catalog, read_sheet


def routes(directory: Path) -> APIRouter:
    router = APIRouter(prefix="/api/datasets")

    def dataset_path(split: str, response: Response) -> Path:
        filename = DATASET_FILES.get(split)
        if filename is None:
            raise HTTPException(status_code=404, detail="Unknown dataset. Use train or test.")
        response.headers["Cache-Control"] = "no-store"
        return directory / filename

    @router.get("/{split}/catalog")
    def catalog(split: str, response: Response) -> DatasetCatalog:
        path = dataset_path(split, response)
        try:
            return read_catalog(path)
        except FileNotFoundError as error:
            raise HTTPException(status_code=404, detail=f"{path.name} is missing") from error
        except (ArrowException, OSError, ValueError) as error:
            raise HTTPException(status_code=422, detail=f"{path.name} could not be read as a dataset") from error

    @router.get("/{split}")
    def dataset(
        split: str, response: Response,
        recipe_id: Annotated[str | None, Query(min_length=1)] = None,
    ) -> DatasetSheet:
        path = dataset_path(split, response)
        try:
            result = read_sheet(path, recipe_id)
        except FileNotFoundError as error:
            raise HTTPException(status_code=404, detail=f"{path.name} is missing") from error
        except (ArrowException, OSError, ValueError) as error:
            raise HTTPException(status_code=422, detail=f"{path.name} could not be read as a dataset") from error
        if recipe_id is not None and not result.lots:
            raise HTTPException(status_code=404, detail="Recipe was not found in this dataset.")
        return result

    return router
