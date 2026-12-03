"""Serve the workspace and two fixed, locally generated dataset files."""

from pathlib import Path

from fastapi import FastAPI, HTTPException, Response
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from pyarrow import ArrowException

from backend.datasets import DATASET_FILES, DatasetSheet, read_sheet

ROOT = Path(__file__).resolve().parents[1]
DATASET_MARKER = '<meta name="recipeforge-datasets" content="enabled">'


def create_app(
    processed_directory: Path = ROOT / "data/processed",
    frontend_directory: Path = ROOT / "frontend/dist",
) -> FastAPI:
    app = FastAPI(title="RecipeForge datasets")

    @app.get("/api/datasets/{split}")
    def dataset(split: str, response: Response) -> DatasetSheet:
        filename = DATASET_FILES.get(split)
        if filename is None:
            raise HTTPException(status_code=404, detail="Unknown dataset. Use train or test.")
        try:
            result = read_sheet(processed_directory / filename)
        except FileNotFoundError as error:
            raise HTTPException(status_code=404, detail=f"{filename} is missing") from error
        except (ArrowException, OSError, ValueError) as error:
            raise HTTPException(status_code=422, detail=f"{filename} could not be read as a dataset") from error
        response.headers["Cache-Control"] = "no-store"
        return result

    @app.get("/", response_class=HTMLResponse, include_in_schema=False)
    def workspace() -> str:
        try:
            html = (frontend_directory / "index.html").read_text(encoding="utf-8")
        except FileNotFoundError as error:
            raise HTTPException(status_code=503, detail="Build the frontend first with pnpm --dir frontend build") from error
        return html.replace("</head>", f"  {DATASET_MARKER}\n</head>", 1)

    app.mount("/", StaticFiles(directory=frontend_directory, html=True, check_dir=False), name="frontend")
    return app


app = create_app()
