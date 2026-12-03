"""Expose raw sheet views of the fixed Train and Test files."""

from pathlib import Path

from fastapi import APIRouter, HTTPException, Response
from pyarrow import ArrowException

from backend.adapters.dataset_sheet import DATASET_FILES, DatasetSheet, read_sheet


def routes(directory: Path) -> APIRouter:
    router = APIRouter(prefix="/api/datasets")

    @router.get("/{split}")
    def dataset(split: str, response: Response) -> DatasetSheet:
        filename = DATASET_FILES.get(split)
        if filename is None:
            raise HTTPException(status_code=404, detail="Unknown dataset. Use train or test.")
        try:
            result = read_sheet(directory / filename)
        except FileNotFoundError as error:
            raise HTTPException(status_code=404, detail=f"{filename} is missing") from error
        except (ArrowException, OSError, ValueError) as error:
            raise HTTPException(status_code=422, detail=f"{filename} could not be read as a dataset") from error
        response.headers["Cache-Control"] = "no-store"
        return result

    return router
