"""Assemble the RecipeForge application from routers and local adapters."""

from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from backend.adapters.parquet import RecipeData
from backend.adapters.storage import Store
from backend.agent.comparisons import ComparisonWorkflow
from backend.http import catalog, datasets, errors, frontend, settings, workspace
from backend.http.comparisons import routes as comparisons
from backend.http.conversations import routes as conversations

ROOT = Path(__file__).resolve().parents[1]


def create_app(
    processed_directory: Path = ROOT / "data/processed",
    frontend_directory: Path = ROOT / "frontend/dist",
    state_path: Path = ROOT / ".proto2/workspace.sqlite3",
) -> FastAPI:
    workflow = ComparisonWorkflow(RecipeData(processed_directory))
    store = Store(state_path)

    app = FastAPI(title="RecipeForge")
    errors.register(app)
    app.include_router(datasets.routes(processed_directory))
    app.include_router(catalog.routes(workflow, frontend_directory))
    app.include_router(conversations.routes(store, workflow))
    app.include_router(comparisons.routes(store, workflow))
    app.include_router(settings.routes(store))
    app.include_router(workspace.routes(store))
    app.include_router(frontend.routes(frontend_directory))
    app.mount("/", StaticFiles(directory=frontend_directory, html=True, check_dir=False), name="frontend")
    return app


app = create_app()
