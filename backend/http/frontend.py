"""Serve standalone preview, the dataset sheet and the connected workspace."""

from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import HTMLResponse


def routes(directory: Path) -> APIRouter:
    router = APIRouter(include_in_schema=False)

    def render(marker: str) -> str:
        try:
            html = (directory / "index.html").read_text(encoding="utf-8")
        except FileNotFoundError as error:
            raise HTTPException(status_code=503, detail="Build the frontend with pnpm --dir frontend build") from error
        return html.replace("</head>", f"  {marker}\n</head>", 1)

    @router.get("/", response_class=HTMLResponse)
    def dataset_page() -> str:
        return render('<meta name="recipeforge-datasets" content="enabled">')

    @router.get("/workspace", response_class=HTMLResponse)
    def workspace_page() -> str:
        return render('<meta name="recipeforge-api" content="/api">')

    return router
