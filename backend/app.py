"""Assemble the RecipeForge application from routers and local adapters."""

import os
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.adapters.dataset_catalog import DatasetCatalog
from backend.adapters.storage import Store
from backend.http import catalog, datasets, errors, settings, workspace
from backend.http.comparisons import routes as comparisons
from backend.http.conversations import routes as conversations

ROOT = Path(__file__).resolve().parents[1]


def create_app(
    processed_directory: Path = ROOT / "data/processed",
    state_path: Path = ROOT / ".proto2/workspace.sqlite3",
    *,
    frontend_origins: list[str] | None = None,
) -> FastAPI:
    catalog_reader = DatasetCatalog(processed_directory, processed_directory.parent / "datasets")
    store = Store(state_path)

    app = FastAPI(
        title="RecipeForge API",
        description="Dataset browsing, agent conversations, recipe comparisons, model settings, and validation reports.",
        openapi_tags=[
            {"name": "Datasets", "description": "Browse fixed Train/Test files and published dataset versions."},
            {"name": "Conversations", "description": "Create conversations, send messages, and read history."},
            {"name": "Comparisons", "description": "Select a Train candidate, confirm the recommendation, and evaluate Test data."},
            {"name": "Reports", "description": "Read saved recommendations and validation evidence."},
            {"name": "Model settings", "description": "Discover models and manage provider settings."},
            {"name": "Agent", "description": "Inspect the function definitions exposed to the model."},
        ],
        docs_url="/docs",
        openapi_url="/openapi.json",
        swagger_ui_parameters={"displayRequestDuration": True},
    )
    if frontend_origins is None:
        configured = os.getenv("PROTO2_FRONTEND_ORIGINS", "http://127.0.0.1:4188,http://localhost:4188")
        frontend_origins = [origin.strip() for origin in configured.split(",") if origin.strip()]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=frontend_origins,
        allow_methods=["GET", "POST", "PUT", "DELETE"],
        allow_headers=["Content-Type"],
    )
    errors.register(app)
    app.include_router(datasets.routes(processed_directory))
    app.include_router(catalog.routes(catalog_reader))
    app.include_router(conversations.routes(store, catalog_reader))
    app.include_router(comparisons.routes(store, catalog_reader))
    app.include_router(settings.routes(store))
    app.include_router(workspace.routes(store))
    return app


app = create_app()
